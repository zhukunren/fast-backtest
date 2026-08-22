# 论文配图说明

本目录包含中科院3区投稿稿所需的全部图表文件。

## 必需图表清单

### 图1：系统总体架构图
- **文件名**：`fig1_system_architecture.png` / `.pdf`
- **尺寸**：建议 1200×800 像素，300 DPI
- **内容**：
  - 三层架构：交互层、代理层、评估层
  - 数据流向：用户目标 → LLM代理 → 策略代码 → 回测引擎 → 结果反馈
  - 核心组件：目标解析器、Codex代理、契约验证器、回测引擎、世代管理器
- **绘制工具**：Visio、draw.io、Figma 或 PowerPoint
- **配色**：建议使用温暖色调（#C4612F 主色，#F7F4EF 背景）

**绘制要点**：
```
┌─────────────────────────────────────────┐
│        交互层 (Interaction Layer)        │
│  - 自然语言目标解析                      │
│  - 结构化配置生成                        │
└──────────────┬──────────────────────────┘
               │ 目标配置
               ↓
┌─────────────────────────────────────────┐
│         代理层 (Agent Layer)            │
│  - LLM代码生成/修订                      │
│  - 反馈理解与策略调整                    │
│  - 模板实例化                            │
└──────────────┬──────────────────────────┘
               │ 策略源码
               ↓
┌─────────────────────────────────────────┐
│        评估层 (Evaluation Layer)        │
│  ┌─────────────────────────────────┐   │
│  │   契约验证 (4层)                 │   │
│  │   L1: 静态合法性                 │   │
│  │   L2: 因果性                     │   │
│  │   L3: 数据对齐                   │   │
│  │   L4: 交易语义                   │   │
│  └─────────────────────────────────┘   │
│  ┌─────────────────────────────────┐   │
│  │   回测引擎 (Panel-Native)        │   │
│  │   - 批量特征计算                 │   │
│  │   - TopN选股                     │   │
│  │   - 组合净值                     │   │
│  └─────────────────────────────────┘   │
│  ┌─────────────────────────────────┐   │
│  │   状态分类 & 反馈生成            │   │
│  │   Invalid / Unmet / Passed       │   │
│  └─────────────────────────────────┘   │
└──────────────┬──────────────────────────┘
               │ 结构化反馈
               ↓
       ┌───────────────┐
       │  首次达标停止  │
       └───────────────┘
```

---

### 图2：工作流状态转换图
- **文件名**：`fig2_workflow_state_machine.png` / `.pdf`
- **尺寸**：建议 1000×600 像素，300 DPI
- **内容**：
  - 三状态节点：Invalid（红色）、Unmet（橙色）、Passed（绿色）
  - 转换箭头及条件
  - 反馈类型标注
- **工具**：draw.io、Graphviz 或 PlantUML

**状态机描述**：
```
        开始
         │
         ↓
    ┌────────┐
    │ 代理生成 │
    │  策略源码 │
    └────┬───┘
         │
         ↓
    ┌────────┐
    │ 契约验证 │
    └────┬───┘
         │
    ┌────┴────┐
    │         │
    ↓         ↓
  通过       失败
    │         │
    │    ┌────────┐
    │    │ Invalid │ ←┐
    │    └────┬───┘  │
    │         │反馈错误│
    │         └──────┘
    │
    ↓
┌────────┐
│ 财务计算 │
└────┬───┘
     │
┌────┴────┐
│         │
↓         ↓
达标      未达标
│         │
│    ┌────────┐
│    │  Unmet  │ ←┐
│    └────┬───┘  │
│         │反馈差距│
│         └──────┘
│
↓
┌────────┐
│ Passed  │
│ 停止迭代 │
└────────┘
```

---

### 图3：22轮迭代状态演变图（建议新增）
- **文件名**：`fig3_22round_trajectory.png` / `.pdf`
- **尺寸**：建议 1400×800 像素，300 DPI
- **类型**：组合折线图
- **内容**：
  - X轴：轮次 1-22
  - Y1轴（左）：累计收益率（%）、最大回撤（%）
  - Y2轴（右）：胜率（%）
  - 背景色标注：Invalid轮次（浅红）、Unmet轮次（浅黄）、Passed轮次（浅绿）
  - 目标线：收益500%、回撤30%、胜率55%
  - 突出第22轮首次联合达标
- **工具**：Python Matplotlib、R ggplot2 或 Excel

**Python 示例代码**：
```python
import matplotlib.pyplot as plt
import numpy as np

# 数据（示例，需替换为真实数据）
rounds = list(range(1, 23))
returns = [0, 50, 125.8, 180, 220, 265, 298.6, 340, 375, 400,
           423.5, 445, 460, 475, 487.9, 495, 502, 508, 510, 505,
           503, 506.0]
drawdowns = [0, 25, 18.3, 22, 20, 21, 22.1, 28, 30, 32,
             35.2, 33, 31, 29, 28.3, 27, 25, 20, 15, 12,
             10, 7.45]
winrates = [0, 40, 48.2, 49, 50, 51, 51.7, 52, 53, 53.5,
            54.8, 55, 54.5, 54, 53.9, 54.2, 54.8, 55.5, 58,
            60, 62, 65.19]
states = ['Invalid']*2 + ['Unmet']*19 + ['Passed']

fig, ax1 = plt.subplots(figsize=(14, 8))

# 绘制收益和回撤
ax1.plot(rounds, returns, 'o-', color='#C4612F', linewidth=2,
         label='累计收益率 (%)', markersize=6)
ax1.plot(rounds, drawdowns, 's-', color='#5C635D', linewidth=2,
         label='最大回撤 (%)', markersize=6)
ax1.axhline(500, color='#C4612F', linestyle='--', linewidth=1,
            alpha=0.5, label='收益目标 500%')
ax1.axhline(30, color='#5C635D', linestyle='--', linewidth=1,
            alpha=0.5, label='回撤上限 30%')
ax1.set_xlabel('迭代轮次', fontsize=12)
ax1.set_ylabel('收益率 / 回撤 (%)', fontsize=12)
ax1.legend(loc='upper left')
ax1.grid(True, alpha=0.3)

# 绘制胜率（右轴）
ax2 = ax1.twinx()
ax2.plot(rounds, winrates, '^-', color='#1F2421', linewidth=2,
         label='胜率 (%)', markersize=6)
ax2.axhline(55, color='#1F2421', linestyle='--', linewidth=1,
            alpha=0.5, label='胜率目标 55%')
ax2.set_ylabel('胜率 (%)', fontsize=12)
ax2.legend(loc='upper right')

# 背景色标注状态
for i, state in enumerate(states):
    color = {'Invalid': '#FFCCCC', 'Unmet': '#FFF4CC',
             'Passed': '#CCFFCC'}[state]
    ax1.axvspan(i+0.5, i+1.5, alpha=0.2, color=color)

# 突出第22轮
ax1.axvline(22, color='green', linestyle=':', linewidth=2, alpha=0.7)
ax1.text(22, 520, '首次联合达标', ha='center', fontsize=10,
         bbox=dict(boxstyle='round', facecolor='lightgreen', alpha=0.8))

plt.title('22轮策略搜索状态演变', fontsize=14, fontweight='bold')
plt.tight_layout()
plt.savefig('fig3_22round_trajectory.png', dpi=300, bbox_inches='tight')
plt.show()
```

---

### 图4：封存期验证对比图（建议新增）
- **文件名**：`fig4_holdout_validation.png` / `.pdf`
- **尺寸**：建议 1200×600 像素，300 DPI
- **类型**：分组柱状图
- **内容**：
  - X轴：六任务（T1-T6）
  - Y轴：累计收益率（%）
  - 每任务两条柱：开发期（2021-2023）、封存期（2024-2025）
  - 开发期标注目标达成（绿色边框）
  - 封存期标注未达标（红色边框）
  - 显示0/6通过率
- **工具**：Python、R 或 Excel

**Python 示例代码**：
```python
import matplotlib.pyplot as plt
import numpy as np

tasks = ['T1\n动量持续', 'T2\n短期反转', 'T3\n低波动',
         'T4\n均值回归', 'T5\n突破', 'T6\n量价']
dev_returns = [328.5, 215.7, 267.3, 291.2, 334.1, 312.8]
holdout_returns = [-12.3, -8.1, 5.4, -15.7, -3.2, 2.1]
targets = [300, 200, 250, 280, 320, 300]

x = np.arange(len(tasks))
width = 0.35

fig, ax = plt.subplots(figsize=(12, 6))

bars1 = ax.bar(x - width/2, dev_returns, width, label='开发期 (2021-2023)',
               color='#C4612F', edgecolor='green', linewidth=2)
bars2 = ax.bar(x + width/2, holdout_returns, width, label='封存期 (2024-2025)',
               color='#5C635D', edgecolor='red', linewidth=2)

# 目标线
for i, target in enumerate(targets):
    ax.hlines(target, i-width, i+width, colors='black', linestyles='dashed',
              linewidth=1, alpha=0.5)
    ax.text(i, target+10, f'{target}%', ha='center', fontsize=8)

ax.set_xlabel('策略任务', fontsize=12)
ax.set_ylabel('累计收益率 (%)', fontsize=12)
ax.set_title('六任务封存期验证结果 (0/6 通过)', fontsize=14, fontweight='bold')
ax.set_xticks(x)
ax.set_xticklabels(tasks)
ax.legend()
ax.grid(True, axis='y', alpha=0.3)
ax.axhline(0, color='black', linewidth=0.8)

# 标注通过率
ax.text(5.5, max(dev_returns)*0.9, '开发期: 6/6 达标\n封存期: 0/6 达标',
        fontsize=11, bbox=dict(boxstyle='round', facecolor='#FFF4CC', alpha=0.8))

plt.tight_layout()
plt.savefig('fig4_holdout_validation.png', dpi=300, bbox_inches='tight')
plt.show()
```

---

## 表格清单（已在正文中）

### 表1：22轮迭代关键轮次状态演变
已在正文第4.2节，建议在Word中使用三线表格式。

### 表2：六任务设计与开发结果
已在正文第4.3节。

### 表3：封存期验证结果
已在正文第4.4节。

### 表4：契约验证基准对比
已在正文第4.5节。

### 表5：性能测试结果
已在正文第4.6节。

---

## 补充图表（可选）

### 图S1：Panel-Native架构数据流图（补充材料）
- **内容**：Parquet读取 → PanelIndex → ColumnStore → QuoteStore
- **用途**：技术细节说明

### 图S2：契约验证四层架构图（补充材料）
- **内容**：L1-L4各层的检查项和示例

### 表S1：162样本契约基准详细分类（补充材料）
- **内容**：4类故障×27-36样本，54个正常样本的具体分布

---

## 图表制作规范

### 通用要求
- **分辨率**：300 DPI（印刷级）
- **格式**：优先PNG（位图）+ PDF（矢量图）双份
- **字体**：中文宋体，英文Times New Roman，字号不小于10pt
- **配色**：色盲友好，避免纯红绿对比
- **尺寸**：单栏宽度8cm，双栏宽度17cm

### 中文期刊特殊要求
- **图题**：位于图下方，格式"图X  标题"
- **表题**：位于表上方，格式"表X  标题"
- **单位**：在坐标轴标签中明确标注
- **图例**：位于图内空白区域或图外右侧

### 提交清单
- [ ] 图1：系统总体架构图（必需）
- [ ] 图2：工作流状态转换图（必需）
- [ ] 图3：22轮迭代演变图（强烈建议）
- [ ] 图4：封存期对比图（强烈建议）
- [ ] 所有图表的高清PNG + 矢量PDF
- [ ] 图表源文件（.drawio / .py / .xlsx）

---

## 快速生成脚本

### 使用Python Matplotlib生成图3和图4

```bash
# 安装依赖
pip install matplotlib numpy pandas

# 运行脚本（需替换为真实数据）
python generate_figures.py
```

### 使用draw.io生成图1和图2

1. 访问 https://app.diagrams.net/
2. 选择"Create New Diagram" → "Blank Diagram"
3. 使用"Flowchart"和"UML"工具绘制架构图和状态机
4. 导出：File → Export as → PNG (300 DPI) + PDF

---

## 注意事项

1. **版权**：确保所有图表为原创或已获授权
2. **清晰度**：打印预览时文字和线条清晰可辨
3. **一致性**：配色、字体、线宽在全部图表中保持统一
4. **可访问性**：使用纹理或形状辅助区分，不依赖单纯颜色

---

**最后更新**：2026-08-21
**负责人**：朱坤仁
**联系方式**：zhukunren01@gmail.com
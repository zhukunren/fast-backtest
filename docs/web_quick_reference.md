# Web前端改进 - 快速参考指南

**最后更新**: 2026-06-30  
**当前版本**: Phase 2 完成

---

## 🎨 设计系统速查

### 色彩
```css
/* 品牌色 - 陶土橙 */
#C4612F  /* 主色 */
#A94E22  /* 悬停/深色 */
#F2E3D6  /* 浅色背景 */

/* 背景 - 温暖奶油色 */
#F7F4EF  /* 主背景 */
#FFFFFF  /* 卡片表面 */
#FBF9F5  /* 软背景 */

/* 文字 */
#1F2421  /* 主文字 */
#5C635D  /* 次要 */
#7D8A7D  /* 辅助 */

/* 语义色 */
#15803d  /* 成功/正收益 - 绿 */
#b91c1c  /* 危险/负收益 - 红 */
```

### 圆角
```css
12px   /* 输入框、小卡片 */
16px   /* 中等卡片 */
20px   /* 大面板 */
999px  /* 按钮、标签（胶囊） */
```

### 间距
```css
8px   /* 最小间距 */
10px  /* 小间距 */
14px  /* 标准gap */
18px  /* 卡片padding */
20px  /* 大间距 */
24px  /* section间距 */
```

### 阴影
```css
/* 静态卡片 */
box-shadow: 0 2px 8px rgba(31, 36, 33, 0.06);

/* 悬停 */
box-shadow: 0 4px 16px rgba(31, 36, 33, 0.1);

/* 选中 */
box-shadow: 0 8px 24px rgba(31, 36, 33, 0.12);
```

---

## 📁 文件结构

### CSS文件（按加载顺序）
```
web/frontend/src/
├── style.css                    # 1️⃣ 全局基础
├── catalog-ui.css               # 2️⃣ 策略库
└── global-enhancements.css      # 3️⃣ 交互增强
```

### 引用方式（main.ts）
```typescript
import './style.css'
import './catalog-ui.css'
import './global-enhancements.css'
```

---

## 🎯 常用类名

### 按钮
```html
<button class="primary-btn">主要操作</button>
<button class="secondary-btn">次要操作</button>
<button class="toolbar-btn">工具栏</button>
```

### 状态标签
```html
<span class="status-pill status-completed">已完成</span>
<span class="status-pill status-failed">失败</span>
<span class="status-pill status-no-signal">无信号</span>
```

### 指标显示
```html
<div class="metric-tile">
  <span class="metric-tile-label">累计收益</span>
  <strong class="metric-tile-value metric-up">+23.5%</strong>
</div>
```

### 卡片
```html
<article class="strategy-card">
  <div class="strategy-card-head">
    <h3 class="strategy-title">策略名称</h3>
    <span class="status-pill">状态</span>
  </div>
  <!-- 内容 -->
</article>
```

---

## 🔧 快速修改指南

### 修改品牌色
**文件**: `style.css` + `catalog-ui.css`

```css
/* 全局搜索替换 */
#C4612F → 你的主色
#A94E22 → 你的深色
#F2E3D6 → 你的浅色背景
```

### 修改背景色
**文件**: `style.css`

```css
:root {
  background: linear-gradient(180deg, #F7F4EF 0%, #F2EBE3 100%);
}
```

### 修改圆角风格
**文件**: `catalog-ui.css`

```css
/* 搜索所有 border-radius */
/* 统一调整为你喜欢的值 */
```

---

## 📊 Git提交记录

```bash
# 第一阶段：视觉改进
081b23e feat(web): 策略库前端视觉改进

# 第二阶段：风格统一  
7aa3ac8 feat(web): CSS风格统一

# 文档
8211239 docs(web): 添加前端改进最终总结
1acef08 docs(web): 添加第二阶段完成总结
```

---

## 🔄 回滚命令

### 回滚到改进前
```bash
git checkout HEAD~4
```

### 只回滚第二阶段
```bash
git revert 7aa3ac8
```

### 只回滚第一阶段
```bash
git revert 081b23e
```

---

## 🧪 测试清单

### 视觉检查
- [ ] 背景色是温暖奶油色
- [ ] 按钮是陶土橙色
- [ ] 正收益显示绿色
- [ ] 负收益显示红色
- [ ] 卡片有圆角和阴影

### 交互检查
- [ ] 按钮悬停有反馈
- [ ] 输入框焦点有陶土橙轮廓
- [ ] 卡片悬停有动画
- [ ] 表格行悬停有高亮
- [ ] 滚动条是温暖色

### 浏览器
- [ ] Chrome测试通过
- [ ] Edge测试通过
- [ ] Firefox测试通过

---

## 📞 常见问题

### Q: 如何修改主色调？
**A**: 搜索 `#C4612F` 全局替换为你的颜色

### Q: 如何切换回蓝色主题？
**A**: `git revert 7aa3ac8 081b23e`

### Q: 某个页面风格不一致？
**A**: 检查是否使用了内联样式或其他CSS文件

### Q: 如何添加深色模式？
**A**: 复制CSS变量，用 `@media (prefers-color-scheme: dark)` 包裹

---

## 📚 完整文档

详细信息请查看：

1. **改进计划**: `docs/web_ui_improvement_plan.md`
2. **第一阶段**: `docs/web_ui_improvements_completed.md`
3. **第二阶段**: `docs/css_unification_completed.md`
4. **总结报告**: `docs/web_frontend_phase2_summary.md`

---

## 🎯 下一步

### 可选优化
- 响应式优化（移动端）
- 深色模式
- 动画增强
- 性能优化

### 维护建议
- 定期检查CSS冲突
- 保持设计系统一致
- 更新文档

---

**快速参考 | 随时查阅 | 持续更新**

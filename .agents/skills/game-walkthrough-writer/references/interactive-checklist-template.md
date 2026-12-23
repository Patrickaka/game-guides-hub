# 交互式「阶段 · 总检查」HTML 组件设计规范

编写每个阶段末尾的「总检查」组件前，必须同时遵守内置 `generative_ui` 技能约束与以下游戏攻略专用约定：

## 1. 布局与高度控制（避免内嵌裁切）
- 使用 `write_file` 在当前会话 Artifact 目录生成 `<game>_stage<N>_checklist.html`（设置 `ArtifactMetadata: { UserFacing: true, RequestFeedback: false, Summary: ... }`），并在正文中通过 `<agent-embed src="file:///..."></agent-embed>` 嵌入（不设置 `height` 属性）。
- 采用 Flush Inline Layout：`<body class="bg-transparent text-[var(--foreground)] antialiased p-0 m-0">`，不额外套全屏背景或固定高度滚动盒，严禁使用 `h-screen` / `min-h-screen` / `100vh`。
- **单页高度严格控制在 450px 以内**：
  - 当总检查项超过 12 项时，采用**单行紧凑 Tab 切换**（如：`核心流程与收集` / `支线与联动收集` / `实时累计进度`），宽屏用 `sm:grid-cols-2` 或 `sm:grid-cols-3` 紧凑网格，确保任意标签页都不触发滚动裁切。
  - 仅引入允许的 Tailwind 脚本 `https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js`，全部颜色使用宿主语义 CSS 变量（`--foreground`、`--muted-foreground`、`--card`、`--card-border`、`--border`、`--primary`、`--primary-foreground`、`--secondary`、`--success`），最小字号 `text-xs` (`12px`)。

## 2. 必备交互功能
1. **顶部状态栏**：阶段标题 + 实时百分比 + `已完成 / 总项数` + 平滑进度条（100% 自动变为 `var(--success)` 并显示达标徽章）+「本页全选 / 取消本页」与「重置清单」按钮。
2. **真实可勾选条目**：整行 `<label>` 可点击，勾选后文字切换淡化与删除线，状态自动通过 `try { localStorage.setItem(...) } catch (e) {}` 持久化（Key 命名规范：`<game_slug>_stage<N>_checklist_v1`）。
3. **实时联动全局累计进度**：
   - 每个影响全局全收集指标的条目绑定 `metric` 字段（如 `spider`、`heartPiece`、`bottle`、`song`、`rumor` 等）。
   - 在「实时累计进度」Tab 与底部常驻的**单行实时累计速览条**中，从**上一阶段基线**动态累加当前已勾选的增量，并以 `var(--success)` 高亮显示本阶段 `+N` 增量。

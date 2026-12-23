---
description: Patrickaka/game-guides-hub 仓库通用工程、缓存与发布护栏
---

# Game Guides Hub 仓库规则

1. **零依赖运行与验证**：本项目后端为 Python 3 标准库 + SQLite，前端为原生 HTML/CSS/JS，无需安装额外依赖即可直接修改代码并运行完整校验：
   - `node --check web/app.js`
   - `python3 tests/check_content.py`（若本机无裸 `python3`，可用 `uv run --python 3.13 python`）
   - `python3 tests/test_server.py`
   - 若修改了 `web/app.js` 的 Markdown 渲染（含 `[[check:...]]` / `[[copy:...]]`）或 `mode: "versioned"` 逻辑，或向 `stages/*.json` 引入多行段落、嵌套列表等结构，须额外用 Node 实跑 `renderMarkdown` 渲染全部游戏全部阶段，确认零转义 HTML 标签、零未替换标记，且多版本指标/进度完全隔离无串扰。
2. **地图资产与缓存不变量**：
   - 攻略路线图统一采用 `1344×756` WebP（`quality=86, method=6`），存放于 `content/games/<game-slug>/assets/`，替换旧图后删除废弃 `.svg`/`.jpg`。
   - 保持 `server/app.py` 中 `image/webp` MIME 显式注册、`?v=<hash>` 匹配时返回 `private, max-age=31536000, immutable`、未带/不匹配 `?v=` 时返回 `private, no-cache`，以及 `ETag`（兼容弱 ETag `W/`）/`Last-Modified` -> `304 Not Modified`。
   - 保持全站私有鉴权门禁；`index.html` 与 `/api/*` 维持 `no-store`，静态与地图资产仅允许 `private` 缓存。
   - 修订已有攻略阶段或为 `mode: "versioned"` 游戏追加新版本时，严禁更改或删除既有 `checklist` 条目的 `id`（长线游戏须按版本号做 ID 前缀隔离，如 `in_v30_*`），以免破坏线上 SQLite 勾选记录；新增游戏或新版本资产时同步补充 `tests/test_server.py` 断言。
3. **主分支推送与自动部署护栏**：
   - 推送至 `main` 会触发 `.github/workflows/deploy.yml` 自动部署到生产环境：**未经用户明确同意不得直接 `git push origin main`**。
   - 推送前必须先 `git fetch origin && git rebase origin/main`，并在 rebase 后重新运行上述 3 项校验全绿后再推送。
   - 提交中严禁包含真实服务器 IP、私有域名、SSH 密钥或登录口令。

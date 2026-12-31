---
description: Patrickaka/game-guides-hub 仓库通用工程、缓存与发布护栏
---

# Game Guides Hub 仓库规则

1. **零依赖运行与验证**：本项目后端为 Python 3 标准库 + SQLite，前端为原生 HTML/CSS/JS，无需安装额外依赖即可直接修改代码并运行完整校验：
   - `node --check web/app.js`、`node --check web/ai.js`、`node --check web/dossier.js` 与 `node --check web/sw.js`（及新增的前端脚本）
   - `python3 tests/check_content.py`（若本机无裸 `python3`，可用 `uv run --python 3.13 python`）
   - `python3 tests/test_server.py`
   - 若修改了 `web/app.js` 的 Markdown 渲染（含 `[[check:...]]` / `[[copy:...]]`）或 `mode: "versioned"` 逻辑，或向 `stages/*.json` 引入多行段落、嵌套列表等结构，须额外用 Node 实跑 `renderMarkdown` 渲染全部游戏全部阶段，确认零转义 HTML 标签、零未替换标记，且多版本指标/进度完全隔离无串扰。
2. **地图资产与缓存不变量**：
   - 地图路线图统一采用 `1344×756` WebP（`quality=86, method=6`），存放于 `content/games/<game-slug>/assets/`，替换旧图后删除废弃 `.svg`/`.jpg`。
   - **攻略书/杂志 PDF 原生入站与 `media/` 资产规范**：外部攻略书或杂志 PDF 入站时，严禁把整页扫描图成批存入仓库做翻图册；须先提取为原生结构化交互数据（如 `dossier.json` 专题馆），仅对不可文字替代的实机编号迷宫图解与纯净立绘做高清 WebP 精裁并存放于 `content/games/<game-slug>/media/`（保持 `assets/` 专放 `1344×756` 路线图/封面/视频）。`media/` 与 `dossier` 接口须同步落实私有鉴权、`?v=<hash>` 1 年 `private, immutable`（缺参/错参降级 `private, no-cache`）、ETag/304、防目录穿越，并在 `/api/bootstrap` 与 `/api/games/<gid>` 透出 `dossierInfo` 及阶段 `floorMaps` 指纹以纳入离线手札包预缓存。
   - **新游戏动态封面标准**：首次新增游戏时，除 `assets/cover.webp` 外，默认通过 `tools/generate_cover_video.py`（`gflow video i2v --model veo-lite --aspect 16:9` 首尾同帧，消耗约 `5` 点每日免费 Flow 额度、不动月度池）自动生成无缝循环 `assets/cover.mp4`，并在 `game.json` 写入 `"coverVideo": "cover.mp4"`；完结章可选配 `celebrationVideo`，难点迷宫可选配 `maps[].video`。
   - 保持 `server/app.py` 中 `image/webp`、`video/mp4`、`video/webm` MIME 显式注册与视频 `Range` (`206 Partial Content`) 支持、`?v=<hash>` 匹配时返回 `private, max-age=31536000, immutable`、未带/不匹配 `?v=` 时返回 `private, no-cache`，以及 `ETag`（兼容弱 ETag `W/`）/`Last-Modified` -> `304 Not Modified`。
   - `web/sw.js` 不拦截 `.mp4`/`.webm` 或带 `Range` 头的请求，确保视频不挤占离线手札包空间。
   - 保持全站私有鉴权门禁；`index.html` 与 `/api/*` 维持 `no-store`，静态与地图资产仅允许 `private` 缓存。
   - 修订已有攻略阶段或为 `mode: "versioned"` 游戏追加新版本时，严禁更改或删除既有 `checklist` 条目的 `id`（长线游戏须按版本号做 ID 前缀隔离，如 `in_v30_*`），以免破坏线上 SQLite 勾选记录；新增游戏或新版本资产时同步补充 `tests/test_server.py` 断言。
   - 跨阶段迁移既有收集品时，须原样保留其既有 `id`（SQLite 以 `(game_id, item_id)` 存进度、不绑定阶段），并同步更新受影响阶段的序号文案、配套 `.webp` 路线图、`references/` 进度档案与 `tests/test_server.py` 阶段条数断言。
3. **主分支推送与自动部署护栏**：
   - 推送至 `main` 会触发 `.github/workflows/deploy.yml` 自动部署到生产环境：**未经用户明确同意不得直接 `git push origin main`**。
   - 推送前必须先 `git fetch origin && git rebase origin/main`，并在 rebase 后重新运行上述 3 项校验全绿后再推送。
   - 提交中严禁包含真实服务器 IP、私有域名、SSH 密钥或登录口令。
4. **前端视觉与成品级设计规范（首次交付即到位）**：
   - 新增或改版任何页面/视图前，必须先通读现有主页视觉体系（`web/styles.css` 与 `web/index.html` 的全局羊皮纸肌理、星盘雕版暗纹、动态封面光晕 `#home-backdrop`、毛玻璃胶囊、内嵌细金框画卷、亮/暗双主题变量），确保风格完全一致，严禁交付与主站割裂的“后台表单/管理页”风格半成品。
   - 优先完整接入数据源可提供的真实视觉素材（如官方封面、奖杯/成就专属原画图标），并在服务端统一做轻量 WebP 本地缓存与 `?v=<hash>` 1 年 `private, immutable` 强缓存（按需分页加载以控流量）；界面内图标统一使用定制矢量 SVG，避免使用粗糙的系统 Emoji 或单调通用占位符，常用交互优先使用胶囊/分段控件而非生硬的原生 `<select>`。
   - 合理规划桌面宽屏与移动端的信息密度和视觉层次：采用沉浸式 Hero、高光摘要/里程碑展柜与多列卡片网格（避免宽屏下单栏长条出现大块无效留白），并在交付前自检桌面与手机响应式观感、亮/暗双主题对比度及降级兜底样式。
   - **共享容器防泄漏、竖图不裁切与暗色对比度**：在共享文章容器（如 `#stage-article`）切换流程页与终极档案等动态视图时，委托事件须保存句柄先删后绑并在离场时显式 `unbind`，异步加载在每次 `await` 后校验当前路由状态防旧响应回写；嵌入竖版/方版实机图解（`.floor-map-frame`）须显式覆写 `aspect-ratio: auto` 防被 `.map-frame` 的 `16/9` 裁切；暗色多主题下 `--primary-fg` 为深色墨字，渐变徽章须提亮底色而非混入纯黑，确保亮/暗主题高对比度。
   - **多游戏泛化去硬编码、跨游戏防串态与亮/暗双主题 WCAG AA**：将专题视图（如 `web/dossier.js`）扩展支持多款游戏时，分类筛选、卡片标签、空态与搜索 placeholder 须数据驱动（禁残留首作专名硬编码，Node 校验须附负向串词断言）；共享容器须记录 `dataset.dosGame = game.id`（`unbind` 时清除）并在 `syncProgress` 双重核验防跨游戏筛选串态；多主题亮色徽章严禁直接套用浅色 `--gold`（`cobalt` 主题下 `--gold` 为天蓝色，警告类胶囊须走 `var(--p3r-warn-soft, var(--gold-soft))` 配亮色压深墨字与暗色 `var(--p3r-warn, var(--gold))` 满足 WCAG AA `>= 4.5:1`），含长胶囊的新容器须启用 `flex-wrap: wrap` 与 `white-space: normal` 防窄屏溢出；前端新消费的 `dossier.json` 引用字段（`checkId`/`stage`/`file`）须同步写入 `tests/check_content.py` 断链校验。
   - **平台优先筛选与前端细节护栏**：站内游戏列表/书架类页面增改分类筛选时，默认将**游戏平台**（`PS5` / `Switch · NS2` / `PC` / `Xbox` / `移动端`，对齐「我的游戏库」）作为顶部第一核心主筛选栏，题材/进度/搜索/排序置于次级筛选条；新增游戏 `game.json` 须规范填写 `platform`、`genre` 与 `tags` 以确保命中全部筛选维度；`amber` 等浅金系卡片主题的亮色标签严禁裸用浅色 `--c-accent`（须显式压深满足 WCAG AA，仅暗色恢复亮色）；带自定义清空按钮的 `type="search"` 输入框须隐藏 `::-webkit-search-cancel-button` 避免双清空键。
5. **攻略内容实机验真与透明披露红线**：
   - 撰写或修订重制版/复刻版/新版游戏攻略时，严禁凭旧版记忆悄悄补位任何支线触发条件、NPC 站位、点位或费用；本阶段写入的每一项收集品与支线均须经当前版本权威源逐条交叉核实。
   - 涉及同区域多点收集（如寻鸡、村内蜘蛛、多处传闻）与跨建筑动线时，须拉取并目视核对当前版本**带小地图的实机截图**以确认真实罗盘方位、紧邻地标与精确总数（文字源与小地图冲突时以实机图为准），严禁仅凭搜索文字摘要或地标名望文生义拼凑“顺路”。
   - 若某细节全网暂未查到当前版本实机实锤，或权威攻略源间存在分歧，必须显式标注并给出实机兜底试错法，严禁包装为确定结论写死；所有支线条件、方位与四处编号（小节标题、收集卡片、清单、路线图）核验一致后再生成或精修路线图。
   - **简中题库防英文污染与奖杯核验**：简体中文攻略的课堂问答、考试、填字、酒单等本地化内容，必须以简中或日版权威源核实，严禁直接照搬英文版独有改题；奖杯/成就等级（金/银/铜）与条件须对照 PSNProfiles 等权威库核验，不凭记忆标注。
   - **禁凭名称望文生义与前置/死线拓扑校验**：严禁依据关卡名、Boss 名或活动名推断强化装备、属性弱点（尤其吸收/反弹属性）与机制；跨阶段编排必须核查前置解锁拓扑序（禁止将依赖后续架桥/剧情解锁的内容排在前序阶段）及限时死线与主线离队期冲突。
   - **计数一致、时效归档与 ID 零漂移证明**：`checklist` 分组标题括号计数（`（N 项）`）须与该组实际条数严格一致；`mode: "versioned"` 专题每次更新须按当日日期重算剩余刷新次数，将已结束窗口保留原 `id` 标为归档并同步更新配图；批量修订既有攻略提交前，须对照 Git 基线校验全站 `checklist[].id` 集合零增删改名。
   - **新入权威书刊/信源必做双向全量交叉核验（防旧攻略残留 + 防纸媒错印）**：向已有游戏融入官方攻略书或杂志 PDF 等高密信源时，严禁只建新专题而不复查既有 `stages/*.json`，亦严禁盲从纸媒反向改错——必须将新信源与全部既有阶段及 `dossier.json` 逐段核对强制潜入天数、昼夜行动锁定期、发预告信是否当日直战、欲石/机关方位、多阶段 Boss 弱点/反吸机制、课堂考试填字与入队窗口；凡遇冲突必须结合当前目标版本实机资料二次定论，明确区分「站内实锤错误」与「纸媒原版残留/错印」后再统一修订。
   - **单源纸媒易反坐标防写死与同类全扫**：对攻略书/杂志独有、站内原稿为空白而未触发冲突的**镜像易反方位坐标**（如「左几/右几」「顺/逆时针」推墙/解谜砖位），禁止未经第二实机源双证即当定论写死；若游戏自带感官或辅助判定（如 DualSense 震动反馈、声画/无障碍视觉提示），须以实机交互判定为第一指引、单源纸媒位置仅标「参考」；一旦用户或实机揪出任一处纸媒笔误，须立即检索并一次性复核全作其余同类点位。
   - **多阶段撰稿与核验双阶段强制“一阶段一子代理”隔离（含配图必审与跨路仲裁）**：无论是**新建多阶段攻略撰稿**还是对既有攻略执行全面复查/结合新信源双向核验，**严禁在主代理单一上下文集中批量生成全部阶段，亦严禁将多个阶段打包塞给 1 到 2 个子代理统包**（防止上下文稀释导致虎头蛇尾或漏查）：① **撰稿波次**：先由主代理锁定全局总分母、阶段边界、ID 前缀与官中译名表，再按**每阶段 1 个专属写作子代理**并行落盘各 `stages/NN.json`；② **核验波次**：每个独立阶段再单独派发 **1 个只读专属精核子代理**，逐日、逐点、逐 Boss、逐题、逐项 `checklist` 并目视核对本阶段全部 `assets/stageNN-map*.webp` 与 `media/` 实机图；③ 主代理汇总跨阶段共享事实冲突（开店日、官中译名、石板/机关归属、前置拓扑等）时，**严禁凭印象二选一，必须经多语种实机源或实机截图二次仲裁定论**后再统一四处同步修订。
6. **AI 联网核实与多主题前端护栏**：
   - **防“伪联网”与降级透明**：凡同时注入本地攻略正文与 `google_search` 的联网核实接口（如 `guide_ask`），联网模式必须使用独立交叉核验 Prompt（要求对照外部权威源补充细节或标出差异，禁止写“优先照抄下文”）并保留英文/ASCII 别名（避免前 4 项中文切片截断 `p3r`/`p5r` 等英文官方名）；响应解析须同时兼容 `steps`、legacy `outputs` 顶层 `annotations` 与 `candidates[].groundingMetadata`，并在 `use_search=False` 或中转降级时严格门控状态、禁止静默伪装已联网（须向前端透出真实 `searchStatus` 与 `searchNote`）。
   - **AI 组件多主题与并发竞态**：`web/ai.css` 中的状态/警告徽章禁止裸用 `--gold` 作警告色（`cobalt` 主题下 `--gold` 为天蓝色，警告应走 `var(--p3r-warn, var(--gold))` / `var(--p3r-warn-soft, var(--gold-soft))`，主色边框走 `color-mix(in srgb, var(--primary) ..., transparent)` 并保留兼容兜底）；`web/ai.js` 发起异步 AI 请求必须在切换阶段时复位加载态并在回调前后校验 `guideKey` 防旧响应串入。

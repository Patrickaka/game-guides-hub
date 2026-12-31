# 攻略书 / 杂志 PDF 原生入站与全流程双向核验手册

本手册用于将用户提供的外部攻略杂志、官方公式书或设定集 PDF（含纯扫描图像型 PDF）高质量融入 `game-guides-hub`，避免「整页扫描图倾倒」与「只建新专题却未复查既有流程」两类常见失误。

---

## 一、先索引定范围，禁止直接倾倒整页扫描图

1. **提取目录与拼版联系表（落盘于对话 `scratch/`，不入业务仓）**：
   - 使用 `uv run --python 3.13 --with pymupdf --with pillow python` 检测 PDF 是否存在文本层；对纯扫描书先将目标章节渲染至 `scratch/<slug>_mag_thumbs/`（如宽 `1200px` WebP）并拼出 12–16 格联系表 `sheet_*.jpg`，通过 `read_file` 快速建立全章节页码地图（系统 / 社群 / 日常日历 / 迷宫 Boss / 补充表 / 奖杯 / 角色设定）。
   - **跨机 Mac iCloud 大 PDF 切片取页**：在 Windows 会话中若用户提供 Mac iCloud 路径（`/Users/.../com~apple~CloudDocs/...pdf`），先查本机 iCloudDrive 缓存是否已落盘；若未同步或体积过大，经 Tailscale SSH 直接在 Mac 侧读取目录并按目标游戏页码切片渲染高清页图，仅回传目标章节图集至本地 `scratch/`，避免整本传输数百 MB 原 PDF。
2. **与用户确认范围与形态**：
   - 多作合刊先确认收录哪一款游戏章节；
   - 默认推荐**全原生结构化交互专题（`dossier.json`）+ 仅精裁不可文字替代的实机编号迷宫图解与纯净立绘**，严禁把数十上百页整页扫描图直接塞进仓库当翻图册。

---

## 二、精裁媒体资产管线（`content/games/<gid>/media/`）

1. **目录职责隔离**：
   - `content/games/<gid>/assets/` 仅保留 `1344×756` 路线图、封面与视频；
   - 攻略书精裁出的人物立绘（如 `560×420`）与非 16:9 的实机编号迷宫走法图统一存入 `content/games/<gid>/media/`，统一压为高质量 WebP（`quality=86, method=6`），单作总体积通常可控制在 `1–2 MB`。
2. **精裁与逐张目视验收**：
   - **角色立绘**：优先裁干净背景，角落若残留半截杂志排版压字须以同色背景无痕覆盖，确保无文字断边；
   - **实机迷宫走法图**：务必保留全部编号、起终点箭头与底部/侧边图例说明（严防底部最后一行序号被裁掉），多张小谜题可拼成清晰网格图；
   - **每张成品必须用 `read_file` 逐张目视复核**，确认无串页杂字、无裁断、无模糊。
3. **非 16:9 展示与挂接**：
   - 在对应 `stages/<NN>.json` 中写入 `floorMaps: [{ title, file, caption }]`；
   - 若 `floorMaps` 承载的是城市寄存箱钥匙图、开放世界区域图集或潜行点位图等**非迷宫类**实机图，必须同步在 `stages/<NN>.json` 显式写入贴切业务语义的 `floorMapsHeading` 与 `floorMapsTag`，避免前端缺省回退为「实机迷宫走法图解」；
   - 前端 `.floor-map-frame` 须显式设 `aspect-ratio: auto`，禁止继承 `.map-frame` 的 `16 / 9` 导致竖版走法图上下被裁切。

---

## 三、结构化档案建模与前后端/离线包接入检查表

1. **数据建模（`content/games/<gid>/dossier.json` + `game.json` 轻量指针）**：
   - 在 `game.json` 添加轻量 `dossier: { file, title, subtitle, sections }`，正文与大数据独立存于 `dossier.json` 避免撑大 `/api/bootstrap`；
   - 社群/收集进度条目的 `unlockCheckId` / `maxCheckId` 直接复用既有 `stages/*.json` 的 `checklist[].id`，实现跨页进度双向实时同步。
2. **后端路由与离线手札包闭环（`server/app.py` + `web/sw.js` + `web/app.js`）**：
   - 档案文件经 `_resolve_dossier_path()` 做单文件名安全解析（防路径穿越），媒体文件经 `resolve_media()` 走私有鉴权 + `?v=<hash>` 匹配返回 `private, max-age=31536000, immutable`（缺参/错参返回 `private, no-cache`）+ ETag/304；
   - **易漏点**：`list_games()` 产出的 `dossierInfo`（`{ hash, media }`）与 `publishedStages[].floorMaps` 必须**同步在 `/api/bootstrap` 与 `/api/games/<gid>` 两个响应构造处显式透传**，否则前端 `computeGameOfflineFingerprint()` 与 `collectGameOfflineItems()` 拿不到指纹与图片列表，导致已有离线用户收不到更新提示或飞行模式缺图；
   - `web/sw.js` 放行 `/api/games/<gid>/dossier` 与 `/content/<gid>/media/<name>` 纳入离线缓存，且 `openDossier()` 的 `X-Offline-Cache: 1/miss` 与 `503` 降级提示须与 `openStage()` 对齐。
3. **前端共享容器与多主题防坑（`web/dossier.js` + `web/app.js` + `web/styles.css`）**：
   - 在持久化共享容器（`#stage-article`）渲染不同视图时，委托事件句柄存入 `container._dosClickHandler` 并在重渲染前先移除、离开专题时显式 `unbind(container)`，避免监听器堆叠；
   - `openStage()` 与 `openDossier()` 在每次 `await` 后均须校验当前路由状态，防止慢请求覆盖已切换的目标视图；非法子专题 hash 统一归一化回退首专题；
   - 暗色多主题下 `--primary-fg` 为深色墨字，渐变印章须向浅色提亮（`color-mix(in srgb, var(--primary) 90%, #fff)`），选中胶囊内的次级角标在暗色下改用 `rgba(0, 0, 0, 0.16)` 保对比度；
   - **多游戏泛化防串词、主题警告色与跨游戏隔离**：扩展 `dossier.js` 接入新游戏时，将奖杯分类、卡片标签、搜索 placeholder 与空态提示均改为由 `dossier.json` 驱动（或按 `systems.kind` 兜底），严禁残留前作专名；`render` 时写入 `container.dataset.dosGame = game.id`、`unbind` 删除并在 `syncProgress` 校验匹配防跨游戏串态；若新游戏使用 `cobalt` 等改写 `--gold` 为天蓝色的主题，新增警告类胶囊（如 `.dos-warn-tag`）严禁裸用 `var(--gold-soft)`/`var(--gold)`，须走 `var(--p3r-warn-soft, var(--gold-soft))` 配亮色压深墨字（如 `#85590c`）与暗色 `var(--p3r-warn, var(--gold))` 以同时保证警告语义与 WCAG AA（`>= 4.5:1`）；新增承载长 `.dos-mini-pill` 的容器（如 `.dos-level-meta`/`.dos-shop-top`）须显式覆盖 `white-space: normal` 防窄屏横向溢出；「仅看未完成」筛选若条目同时挂有主 `checkId` 与副 `warpCheckId` 等联动项，须全部勾选后才视为完成。

---

## 四、强制全流程双向交叉核验（防旧攻略残留 + 防纸媒错印）

无论是**从零新建整作多阶段攻略**，还是向已有游戏融入新攻略书，均强制执行 **双阶段「一阶段一子代理」隔离流水线**（严禁主代理集中通写多阶段，亦严禁把多个阶段打包塞给 1 到 2 个子代理统包）：

- **波次一（新建攻略撰稿）**：主代理先基于全书索引与精读汇总锁定全局总分母、各阶段边界、`checklist[].id` 命名与前缀、官中译名表及已精裁 `media/` 清单，再按**每阶段 1 个专属写作子代理（`self`）**并行撰写并落盘 `01.json` 到 `NN.json`，确保每个阶段各自只专注对应杂志页图、从首章到终章保持同等手把手详度；
- **波次二（独立只读精核）**：撰稿完成后（或向既有游戏补入攻略书后），为每个独立阶段各自单独派发 **1 个只读专属精核子代理（`research`）**并行复核 `stages/NN.json`、配套 `assets/stageNN-map*.webp` 与 `media/` 实机图（若 `dossier.json` 含独立总表可另派核验或结合独立 Code Reviewer 联合复核），最后由主代理统一做跨阶段拓扑对齐与二次仲裁定论：

1. **8 类高频必核项**：
   - **强制分日潜入与认知阻断**：核对是否存在中途强制撤退（如斑目画室屏障、新岛检察厅屏障、丸喜触手屏障），严禁把 2 天迷宫写成“1 天一次确保”造成死档陷阱；
   - **发预告信是否当日直战**：区分“次日决战”与“发信当日直接进宫殿打 Boss”（如双叶、狮童），核准最后确保路线日、最后发信日与 X-Day；
   - **连续剧情锁定期与行动限制**：核查考试前后、修学旅行、校园封锁期与昼夜限定（`×` / `△`），防止把自由社群或周日商店排进锁死日；
   - **欲石/宝箱/机关罗盘方位与精确解法**：核对带小地图实机截图，补齐密码锁数字、二进制灯板码、认证问答与走法图步序；
   - **强敌与多阶段 Boss 弱点/反吸禁忌**：严查物理无效、多臂双反射、阶段换形态机制，杜绝推荐反弹/吸收属性；
   - **队友入队/离队时间窗**：核对限定技能学习日（如爵士周日）与剧情战阵容，避免推荐尚未入队或已离队的角色；
   - **简中 vs 繁中 / 原版题库隔离**：核对课堂问答、考试、电视问答与填字，防止把原版旧答案或英文/繁中改题混入简中库；
   - **跨文件口径统一**：核查阶段正文、阶段清单文案、配图 `caption`、尾章总结与 `dossier.json` 之间零自相矛盾。
2. **双向判伪（严禁盲从纸媒反改）**：
   - 攻略书自身常夹带**原版遗留技能表、错印截止日、繁简混印或排版笔误**；凡杂志与站内冲突，必须结合目标版本实机资料（简中/日版权威 wiki、实机截图）二次裁定，明确列出「站内实锤错（必修）」与「纸媒误印（不跟改）」。
   - **严防“无冲突单源细节”盲抄**：当站内旧文原本为空白、杂志独有细粒度「左N/右N」「顺/逆时针」等对称坐标（如震动手掌墙、机关砖序）时，不会触发双向冲突告警但纸媒极易印反左右。此类点位未经多源实机双证不得写死；若游戏内自带触觉震动、音效或无障碍视觉提示，须优先写明实机交互判定法并将单源纸媒坐标标为参考；一旦实机发现 1 处左右印反，须立即全局检索同作其余同类点位统一排雷。
3. **顺手补齐详度**：
   - 若发现中后期阶段正文偏简略，直接将核验过的密码、机关步序、Boss 全波次弱点表、关键借书/网购/发榜领奖/暂封期提醒同步写入对应阶段，保证全作详度前后一致，同时严格保留全部既有 `checklist[].id` 不变。
4. **既有配图必审与跨子代理分歧二次仲裁**：
   - 每个阶段专属子代理除逐行核对 `stages/<NN>.json` 外，**必须用 `read_file` 同步目视核查本阶段全部既有 `assets/stageNN-map*.webp`**（重点查旧版机制残留、错字人名、过期计数与 AI 生造译名）；
   - 多路子代理并行回报后，主代理先单列所有跨阶段口径冲突点（如设施开放日、官中译名、编号体系），逐项经日/英/简中权威实机源或杂志实机截图二次仲裁锁定唯一真相，再统一同步改完 `game.json`、`dossier.json`、`stages/*.json` 与受影响配图。

---

## 五、交付前五项必跑校验

1. `node --check web/app.js`、`web/ai.js`、`web/dossier.js`、`web/sw.js`；
2. `uv run --python 3.13 python tests/check_content.py`（须覆盖前端实际消费的全部 `dossier.json` 引用字段——包括 `floorMaps`、`hubMaps`、`levels[].checkId/warpCheckId/stage`、`systems.bosses[].stage`、`trophies[].checkId/stage`、`trophySummary` 计数一致与 `media/` 文件存在性，避免新增前端消费字段漏加校验）；
3. `uv run --python 3.13 python tests/test_server.py`（补充未登录 `303`/`401`、非法 `?v=` 降级 `private, no-cache`、304、目录穿越 `404`、`/api/bootstrap` `dossierInfo` 以及新游戏阶段 `floorMaps` 哈希与 `media/` 实机图缓存断言）；
4. Node 实跑 `web/app.js` 的 `renderMarkdown` 渲染全站全部阶段（零未替换 `[[check:...]]`、零转义 HTML、零畸形表格，表格内勿写原始 `<br>`），并实跑 `GuideDossier` 多游戏全专题渲染校验（包含零前作硬编码串词、零监听器泄漏、跨游戏 `syncProgress` 不串态断言）；
5. 对照 `git show HEAD:...` 脚本证明全站 `checklist[].id`、`metric`、`metricValue` 与分组标题括号计数（`（N 项）`）100% 零漂移。

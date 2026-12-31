---
name: game-walkthrough-writer
description: >-
  编写单机/主机游戏的分段 100% 全收集流程攻略，以及长线网游/二游的版本专题攻略与版本迭代更新时使用。
  当用户要求撰写某款游戏的分阶段全收集攻略、续写下一阶段攻略、编写或更新长线游戏某版本的限时活动/兑换码/新玩法图纸/卡池抽卡专题、为攻略定制或替换风格化插画路线图/概览图，或整理可交互勾选的总检查清单时激活。
---

# 游戏分段 100% 全收集攻略编写规范

本技能用于独立调研并产出高质量、单向零回头路、带定制风格插画路线图与可交互「总检查」的分段全收集攻略，并支持发布至个人攻略站「Patrick 的冒险手札」（`Patrickaka/game-guides-hub`）。

> **按需参考手册（渐进读取）**
> - 长线版本更新类游戏（`mode: "versioned"`，如《无限暖暖》）：[versioned-guide-workflow.md](./references/versioned-guide-workflow.md)
> - 攻略书 / 杂志 PDF 原生入站与双阶段一阶段一子代理流水线：[pdf-dossier-ingestion.md](./references/pdf-dossier-ingestion.md)
> - 风格化路线图 / 无字封面 / 动态视频 / Pillow 精校：[map-illustration-pipeline.md](./references/map-illustration-pipeline.md)
> - 对话内交互式总检查 HTML 模板：[interactive-checklist-template.md](./references/interactive-checklist-template.md)
> - 各游戏累计进度档案：`references/<game>-progress.md` 或 `references/<game>-versions.md`

---

## 一、编写前准备（独立查证，严禁照抄）

1. **锁定版本与重制版「零先验假定」**：未说明平台/版本时先确认，绝不套用旧版攻略；面对重制/复刻/强化版，严禁凭原版记忆补位，任何支线与收集品均须重查当前版本实机机制。
2. **多信源交叉核实（精确到单收集品 4 要素）**：
   - 使用 `search_web` 交叉核对 2–3 个权威源（日：GameWith / Game8 / Gamepedia；英：IGN / NintendoLife / Zelda Dungeon / VGC；中：游民星空 / BiliWiki 等），对本阶段每一项支线、收集品逐条核实：**① 前置 flag**（确认本阶段前 100% 满足，拿不准不塞前序）、**② 时间/时代/门禁限制**、**③ 接取与交付 NPC 确切位置**、**④ 费用与奖励**。
   - 信源冲突时用日/英/中多语种精准二次检索（如 `<重制版名> <支线/NPC名> 発生条件 / trigger`）定论；暂缺实机实锤或权威源分歧时，显式标注并给实机兜底试错法，严禁写死包装成定论。
3. **空间多点收集必查带小地图实机图**：同区域多点收集（寻鸡、城镇蜘蛛、多处传闻/宝箱、跨建筑动线）严禁凭文字摘要或地标名猜方位；必须目视核对当前版本带小地图实机截图，逐点核销「编号 → 真实罗盘方位 → 紧邻地标 → 到达方式 → 精确总数」（文字与小地图冲突以小地图为准）。先定稿验真再出图，交付前互查**小节标题 / 收集卡片 / checklist / 路线图**四处一致。
4. **译名、本地化题库与机制防臆测**：
   - 凡有官中的游戏须主动查权威简中源锁定全部译名（**绝不反问用户**）；若用户纠正任一译名，顺带复查同阶段及已发布阶段其余专有名词。
   - 简中课堂问答/考试/填字/酒单以简中或日版实机为准（禁英文改题污染）；奖杯等级/条件核对 PSNProfiles；严禁凭关卡名或 Boss 名推断装备与属性弱点（重点防吸收/反弹写反）；跨阶段须核查前置解锁拓扑与主线离队期。
5. **多阶段双隔离（一阶段一子代理）与 PDF 入站**：多阶段攻略的**撰稿与核验双阶段**均强制**每阶段单独派发 1 个专属子代理**（严禁集中通写或打包），PDF 入站遵循「原生交互 + 精裁图解 + 双向核验」，完整流程见 [pdf-dossier-ingestion.md](./references/pdf-dossier-ingestion.md)。
6. **全局口径与进度档案**：首次开启新游戏（第 01 阶段前）先列「一、全收集目标（精确总分母）」与「二、阶段划分总表」；续写既有游戏先读 `references/<game>-progress.md`（如 [oot-switch2-progress.md](./references/oot-switch2-progress.md)），严格承接累计基线、阶段编号、译名与总分母。

---

## 二、单向零回头路排版结构（单阶段范式）

> 若为《无限暖暖》等 `mode: "versioned"` 长线版本更新类游戏，先读 [versioned-guide-workflow.md](./references/versioned-guide-workflow.md) 并按专题范式编写。

每个单机阶段固定采用 5 段骨架：

1. **阶段大标题与「阶段概览」表**：列出预计耗时、本阶段新增核心收集（按该游戏核心指标）、联动/可选收集及**阶段结束位置**。
2. **配套风格化攻略图**：通常 1–4 张，置阶段概览后或对应大区域开头。
3. **按真实跑图顺序展开区域分节（`N.1`、`N.2`…）**：
   - 进入复杂区域/迷宫前先给一行紧凑「路线顺序概览」节点流。
   - **全收集无缝融入主流程**：本阶段顺路可拿的支线、隐藏收集、图鉴、联动传闻/成就、宝箱与小游戏按脚步顺序直嵌对应步骤，严禁堆到文末迫使走回头路；关键收集用引用块标明编号/位置/拿法/时期限制/易漏提醒，联动/支线用统一加粗标签（如 **`【传闻 034 · ...】`**），谜题/靶子/谱面/潜行附极简步骤卡或表格。
   - **正文不写「暂时无法完成的收集」**：缺道具/缺进度暂不能拿的项不写入正文列表，仅登记在 `references/<game>-progress.md` 供后续顺路回收。
   - **全流程一贯手把手详度（严禁前详后简）**：中后期不得退化为大纲体——① 密码锁、灯板、多步开关与认证问答必给精确数字/步序/选项原文（呼应实机图编号）；② 多阶段 Boss 与强敌附结构化对策表（各阶段弱点、免疫/吸收/反弹禁忌、必防大招）；③ 日程类游戏标明连续剧情锁定期、强制分日潜入、发信是否当日直战、设施暂封、发榜领奖与必借神书/限定技能日。
4. **「第 N 阶段 · 总检查」（可交互组件）**：禁止仅输出静态 Markdown `- [ ]`；先读内置 `generative_ui` 技能与 [interactive-checklist-template.md](./references/interactive-checklist-template.md)，在当前对话 Artifact 目录创建可勾选 HTML 组件（单标签高度 `< 450px`、支持亮暗主题与本地保存），通过 `<agent-embed>` 嵌入，末尾补充防永久错过说明。
5. **「下一阶段预告」引用卡**：标明下一阶段编号、标题与核心待办，与阶段总表一致。

---

## 三、配套风格化攻略图规范（一游一风，同游锁定）

除非用户要求纯文字，否则每阶段按区域/楼层复杂度灵活配图（通常 1–4 张 16:9 横图，以留白舒适、中文不拥挤为准）。完整命令、Prompt 模板、6 套画风参考、Pillow 精校算法与视频脚本详见 [map-illustration-pipeline.md](./references/map-illustration-pipeline.md)：

1. **一游一风，同游锁风**：新游戏先按题材拟定专属画风与首页 `theme`（`emerald` / `rose` / `cobalt` / `amber` / `crimson` / `violet`）记入 `references/` 进度档；第 1 张路线图定调后，后续同游阶段一律传入已验收成品图作 `--ref` 锁风，不复制旧地形与内容。路线图统一保留 16:9 骨架、顶部横幅、编号动线、4–12 字简中标签与角落要点框。
2. **默认出图渠道与降级**：默认串行调用本机 `gflow-cli` 走 Google Flow `nano3` `16:9`（原生 2K，不耗 Antigravity 配额、0 抵用金；仅用户明确指定时才调内置生图工具）。无 `gflow`、登录失效、限额或遇风控/人机验证时立即停止（绝不绕过），降级输出中文 Flow Prompt 卡片由用户手动生成（或经同意切 `nano2`）；草稿期可用 `generative_ui` SVG 应急。
3. **新游戏无字封面与动态封面**：首次新增游戏须同步纯文生图生成全出血无字 16:9 `assets/cover.webp`（**严禁把带文字边框的路线图传作 `--ref`**），再默认用 `tools/generate_cover_video.py`（`veo-lite`，约耗 5 点每日免费 Flow 额度）生成无缝循环 `assets/cover.mp4` 写入 `game.json` 的 `coverVideo`；难点迷宫/完结章可选配 `maps[].video` / `celebrationVideo`。
4. **严对齐、必验收、精校与统一 WebP**：图面仅绘本阶段内容且文案逐字对齐 `stages/<NN>.json`；成品必须目视并做 2× 局部查字，少量小字畸变直接按原高分图做 Pillow 精校，不反复整图重抽；最终统一导出 `1344×756` WebP（`quality=86, method=6`，命名 `stage<NN>-map<K>.webp` 或 `v<ver>-<NN>-map<K>.webp`）。

---

## 四、交付前自检清单

- [ ] **零回头路**：本阶段顺路支线、联动、图鉴均已按脚步顺序嵌入主流程？
- [ ] **逐项实机与小地图核验**：前置 flag、时间限制、交接点与多点罗盘方位均经实机源/小地图核实，分歧或未实锤项已明示兜底法？
- [ ] **四处编号强一致**：小节标题、收集卡片、checklist 与路线图的编号、归属和动线完全一致？
- [ ] **版面清爽**：正文未夹带「暂时无法完成的收集」清单？
- [ ] **版本与官中译名**：当前版本差异与官中专有名词已在正文、清单、路线图与进度档四处统一？
- [ ] **本地化与机制核实**：简中题库无英版改题污染，Boss 装备/吸收反弹、奖杯等级与跨阶段前置拓扑均已核准？
- [ ] **详度前后一致**：中后期密码/开关步序、Boss 多阶段对策与日程锁定期均已写透，无前详后简？
- [ ] **计数与 ID 零漂移**：`checklist` 分组括号计数与条数吻合；修订既有攻略已对照 Git 基线确认全站 `checklist[].id` 零增删改名，跨阶段图已在 `maps[].caption` 写明差异？
- [ ] **图文与封面验收**：路线图已 2× 目视验收零错字、贴合锁定画风且不混入他阶段内容；新游戏已配套无字 `assets/cover.webp`、动态 `assets/cover.mp4` 与匹配 `theme`？
- [ ] **总账严密**：概览增量、清单项数、上阶段基线 + 本阶段新增 = 当前累计，总分母不变？
- [ ] **交互组件达标**：`<agent-embed>` 组件高度 `< 450px`、亮暗自适应、勾选联动并本地持久化？
- [ ] **进度留档**：已同步更新 `references/<game>-progress.md`（或 `-versions.md`）累计基线？

---

## 五、审核通过后发布到「Patrick 的冒险手札」攻略站

本仓库推送 `main` 后由 GitHub Actions 自动测试并部署上线，须同时遵守仓库 [AGENTS.md](../../../AGENTS.md) 全部工程与部署护栏：

1. **先审核、后发布**：先在对话呈现完整攻略、图与交互总检查；**仅用户明确认可后才写入仓库并推送**。
2. **结构化落盘与联动规范**：
   - **新游戏**：创建 `content/games/<slug>/game.json`（规范填写 `"platform"`、`"genre"`、`"tags"`、`"cover": "cover.webp"`、`"coverVideo": "cover.mp4"`、`"theme"`、全局 `metrics`、`stagePlan`；PDF 入站配 `dossier`）、`stages/`、`assets/`（及精裁实机图 `media/`）。
   - **新阶段**：创建 `stages/<NN>.json`（`overview`、`maps`、`markdown`、`checklist`，正文嵌 `[[check:<item_id>]]`，影响总指标项标 `metric`；非迷宫 `floorMaps` 显式写 `floorMapsHeading`/`floorMapsTag`），配图放 `assets/` 并清理废弃 `.svg`/`.jpg`。
   - **稳定 ID 与迁移/译名联动**：修订既有阶段严禁改动已有 `checklist[].id`（保 SQLite 进度）；跨阶段迁移保留原 `id`，一次性同步前后阶段序号文案、路线图（优先原图 2× Pillow 局部精校）、`references/` 进度档与 `tests/test_server.py` 条数断言；修正既有译名须四处联动（正文/清单/配图/进度档）并用 `rg --hidden` 确认无旧词残留。
3. **校验、Rebase 与部署闭环**：
   - 运行 `node --check web/app.js web/ai.js web/dossier.js web/sw.js`、`tests/check_content.py`、`tests/test_server.py`（新增游戏/封面/图集/版本须补资产与缓存断言；修订既有攻略对照 `git` 核验全站 `checklist[].id` 零漂移）。
   - 确认无服务器 IP、私有域名、SSH 密钥或口令泄露，同步更新 `references/` 进度档案。
   - 推送前执行 `git fetch origin && git rebase origin/main` 并**重跑全部校验全绿**，再 `git push origin main`（大图可带 `-c http.postBuffer=52428800`），用 `gh run list` / `gh run watch --exit-status` 确认自动部署成功。

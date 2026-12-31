# 风格化攻略插画图：定调、出图、中文精校与 WebP 导出手册

本手册规范「Patrick 的冒险手札」16:9 风格化路线图、无字封面与动态视频的完整产线，遵循 **「一游一风，同游锁定」**。

---

## 1. 一游一风：画风与首页 `theme` 参考库

新游戏出第 1 张图（或换新画风）前，按题材选定专属画风与卡片 `theme`（对应 `web/styles.css` 内置 6 套亮暗双适配色系）并记入 `references/<game>-progress.md` / `-versions.md`：

| 题材 / 气质 | 推荐配图画风 | 视觉与边框特征 | 精校墨色倾向 | `theme` |
| --- | --- | --- | --- | --- |
| **经典奇幻冒险 / 田园**<br>（如《时之笛》） | 复古羊皮纸手绘水彩冒险地图 | 暖米羊皮纸、花纹卷轴边框、顶部丝带横幅、指南针、暖红圆标与暗红虚线箭头 | 亮暖底配深棕 `#342212` | `emerald`（默认单机色） |
| **童话换装 / 欧式时尚**<br>（如《无限暖暖》） | 欧式梦幻时尚手账 / 高定绘本风 | 珍珠白与粉/紫/晴空柔和渐变底、香槟金 Art Nouveau 细边、微投影手账卡、宝石圆标与星光箭头（禁航海罗盘） | 奶油底配深莓紫 `#3D2442` / 深玫瑰褐 `#4B2E39` | `rose`（默认版本色） |
| **科幻 / 赛博 / 都市机能**<br>（如《绝区零》《2077》） | 暗色战术 HUD / 霓虹机能杂志风 | 深炭灰/深海蓝网格、斜切角机能边框、荧光青/电光黄/品红动线与战术雷达微标 | 深底配浅白/冰青 `#F2F6FF` | `cobalt` |
| **国风 / 武侠 / 和风动作**<br>（如《黑神话》《仁王 3》） | 宣纸水墨堪舆图 / 烫金古籍长卷 | 温润宣纸或浅赭底、工笔墨韵留白、朱砂印章编号、赤金路径与云纹/回纹细框 | 宣纸底配徽墨黑 `#231F1E` | `crimson` |
| **哥特暗黑 / 异世界 / 暗夜都市**<br>（如《空洞骑士》《如龙极 3》） | 铜版钢笔手记 / 彩绘教堂暗纹 / 霓虹暗卷 | 石刻/暗纹底、银紫或古铜细框、高对比光晕动线与徽章 | 按底板明暗采样对齐 | `violet` |
| **JRPG / 古迹 / 蒸汽奇幻**<br>（如《八方旅人》《DQ7R》） | 复古旅人手绘水粉 / 暖金绘本风 | 琥珀暖光、木牌/羊皮纸饰框、复古印章与手绘图标 | 亮暖底配深褐 `#3B2816` | `amber` |

**全站不变骨架**：16:9 横图、顶部清晰横幅、按真实动线编号区块与箭头、4–12 字简中标签、角落要点框；同游戏第 1 张定调后，后续全阶段必须传入同游成品图作 `--ref` 锁风；入库规格统一 `1344×756` WebP（`quality=86, method=6`）。

---

## 2. 出图渠道、命令与排障

### 2.1 首选：本机 `gflow-cli` 自动调用 Google Flow（`nano3` `16:9` 2K）

使用用户个人 Flow 每日图片配额，**不耗 Antigravity 配额、0 AI 抵用金**（切勿传 `--provider gemini`）。

1. **环境与项目预检**：
   - 将本地 bin（Windows `$env:USERPROFILE\.local\bin`，Linux/macOS `~/.local/bin`）拼入 `PATH`，执行 `gflow credits user --json` 确认 `authenticated: true`（不扣费）；未安装或未登录直接走 2.2 降级模式。
   - 复用同游戏项目：`gflow project list --json` 查找，或 `gflow project create --title "<project-name>" --json` 新建（禁位置参数；PowerShell 禁覆写只读 `$pid`，改用 `$projId`），生图统一带 `--project <project_id>`。
2. **环境变量与跨平台防坑**：
   - 必设：`GFLOW_CLI_AGENT_CENTRIC_COMPOSER=1`（走新版 UI 路径保 0 抵用金）、`GFLOW_CLI_OUTPUT_DIR=<当前对话 scratch/>`（`--out-file` 须落在此目录防 `exit 13` `SecurityError`）、`GFLOW_CLI_UPDATE_CHECK=0`。
   - Windows PowerShell 5.1 传中文/多行/含引号 Prompt 时，设 `$env:PYTHONUTF8 = "1"` 与 `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`，**统一改由 Python `subprocess.run([gflow_exe, "image", "i2i", prompt, ...], env=...)`**（或 UTF-8 `.txt` 读入），防止中文乱码与 Click `Got unexpected extra arguments`。
   - **`rc=9` 分层恢复**：Prompt 优先正面陈述，避免否定词及中文爆破/禁止类敏感词（如 `NO bomb`、`炸弹`、`禁`）。单张偶发 `rc=9` 先按瞬态超时单次重试；若同阶段连撞 `rc=9`，多为中文游戏术语触发内容词面拦截（如幼称/身体部位/打击词组合，例「童子」+「打胸口」），须改写为中性正面战斗表述（如「罗城门迎战茨木」「攻其核心弱点」），必要时把 `--ref` 换为同游另一张无争议成品图再试。
   - **局部修补 vs `i2i` 重绘**：插画主体正确仅文字/数字/日期/奖杯错 → 走 **2× Pillow 精校**（0 额度、零漂移）；插画主体/装备/方位画错 → 把**原成品图作 `--ref`** 走 `i2i` 局部重绘，声明锁定其余卡片与底图不变、仅重绘出错卡片。
3. **串行生图命令（严禁并发多开浏览器）**：
   - **新游戏首张定调图 / 换画风首图（不带旧风 `--ref`）**：
     ```powershell
     gflow image t2i $prompt --project "<project_id>" --model nano3 --aspect 16:9 --out-file "<scratch>\<name>.jpg" --json
     ```
   - **同游戏续图（带同游已定调成品 `.webp`/`.jpg` 作 `--ref`）**：
     ```powershell
     gflow image i2i $prompt --ref "<同游戏成品图>" --project "<project_id>" --model nano3 --aspect 16:9 --out-file "<scratch>\<name>.jpg" --json
     ```
   - 从输出 JSON 的 `images[0].local_path` 读实际路径（勿硬编码 `.png`），原生为 `2720×1530`。
   - **异常边界**：`exit 47`（`nano3` 2K 配额用尽）询问改 `--resolution 1k` 或 `--model nano2`（`1376×768` 无头直连）；`exit 3/8/12`（登录失效）、`exit 10`（WAF）或人机验证立即停止并通知用户切 2.2 降级（绝不绕过）。

### 2.2 降级渠道与构图约束

- **降级（无 `gflow` / 鉴权或风控中断 / 手动挑图）**：输出带序号、`16:9`、画风与参考图建议的中文 Flow Prompt 卡片，由用户在 `flow.google.com` 生成后拖入对话完成规范化与压图。**仅用户明确指定时**才调用内置生图工具。
- **拆图与 Prompt 铁律**：单阶段按独立区域/楼层灵活拆 `1–4` 张（`stage<NN>-map<K>.webp` / `v<ver>-<NN>-map<K>.webp`）。首图写清材质/边框/徽章/墨色并排除冲突元素；续图声明“仅继承参考图画风与版式，绝不复制地形、物件与文字”；全部中文标签用双引号逐字对齐 `stages/<NN>.json`，末尾附「仅绘制双引号内的文字，切勿将纯画面装饰描述词印成文字」。

---

## 3. 中文逐字核验与 Pillow 局部精校

1. **规范化与 2× 放大巡检**：将 `2720×1530` 原图经 `Image.LANCZOS`（长宽比微偏则居中微裁）缩放至 **`1344×756`**；用 `uv run --python 3.13 --with pillow python` 对所有横幅、卡片、底部清单框做 **2× 放大 + 像素坐标网格**目视逐字核对；零错字零粘连则直接导出 WebP。
2. **局部覆写规则（仅存在错字/粘连时执行）**：
   - **防 WebP 代际劣化**：必须从原始未压缩源图（`gflow` 2K 原图 / 用户原图）修补后一次性导出；对已入库 `.webp` 做二轮微调前，必先 `git checkout HEAD -- <file>`（或重载 `scratch/` 原图）恢复基线，严禁多代叠加有损覆写。
   - **5 类底色自适应修补**：
     - **纯色/浅纹卡片框**：采样框内干净像素中位数 RGB，按画风叠微弱纸纹（纸质/手账 `sigma ≈ 1.2–1.8`；扁平 HUD `sigma = 0`）+ 1px 软边贴回；多行清单框下界 `y1` 须比末行字脚多留 **5–8px** 盖净残影。自动探测白卡左右内界时，切勿按“该列白像素占比 > 阈值”（会被密集旧字笔画截断），须对 `[y0-3, y1+5]` 宽带用 **`is_white.any(axis=0)`** 测全宽再内缩 6px；同时改动同一卡片的标题与副文案时，须合并为单个大矩形一次擦净并用纵向渐变底 + 单张 2× RGBA 图层重排，杜绝两行交界残留 2–4px 旧字脚或纯色补丁色差。
     - **柔和单向渐变底**：对文本框上下干净边做纵向线性插值；若顶边紧贴徽章/边框致 RGB 三通道和差 `> 25`，自动回退取底边干净色。
     - **深色双向渐变横幅**：禁填纯色块；采样上下各 `5px` 干净带的**逐列中位数** → 水平 `21px` 盒式平滑去噪 → 逐列纵向线性插值，无痕还原双向渐变。
     - **斜切角卡片边框保护**：先扫描目标行 `y` 从白底向右首个边框像素 `x_border`，将擦除右界锁定为 `x_border - 4`、文字 `max_width`/`cx` 留足 `6–14px` 余量，兼顾清净旧字与不伤斜边。
     - **倾斜便签/旋转框**：对原图标题暗像素做 `np.polyfit(xs, ys, 1)` 反算倾角 `angle_deg = -degrees(atan(slope))`，在独立透明 RGBA 图层渲染后经 `Image.Resampling.BICUBIC` 旋转贴回。
   - **字体与抗锯齿**：优先粗黑体——Windows `C:\Windows\Fonts\SourceHanSansCN-Bold.otf`（回退 `NotoSansSC-VF.ttf` / `msyhbd.ttc`），Linux `NotoSansCJK-Bold.ttc`（`index=2` 为 SC）；字色从同卡片干净笔画采样对齐；在 **2× RGBA 图层**绘制后 `Image.LANCZOS` 下采样合成。
3. **双复检**：覆写后必须同时目视检查 **2× 局部裁切图 + 完整成品图**，确认无贴边裁切、残影或接缝色差。

---

## 4. 导出 WebP 与测试联动

- 统一保存至 `content/games/<slug>/assets/`，参数固定 `format="WEBP", quality=86, method=6`（`1344×756` 约 180–260 KB）。
- 删除被替换的旧 `.svg`/`.jpg`；同步 `stages/<NN>.json` 的 `mapsHeading`/`maps` 文案及 `tests/test_server.py` 资产断言。
- 无需手拼 `?v=`：`server/app.py` 的 `FileFingerprintCache` 自动计算内容哈希并下发 `private, max-age=31536000, immutable` 与 `ETag`/`304`。

---

## 5. 首页无字封面（`cover.webp`）与动态视频

1. **无字封面（首增游戏必做）**：
   - 在同游戏 Flow 项目下**串行**执行纯文生图 `gflow image t2i --model nano3 --aspect 16:9`（**严禁传带字/带框的路线图作 `--ref`**）。
   - Prompt 用简洁英文聚焦代表性地标/器物（无版权 Logo），四角保持景深/天空留白以承接首页四角磨砂角标，末尾附：
     `Pure full-bleed scenic painting with no borders, no frames, no UI elements, no watermarks, no text, no letters, and no numbers anywhere.`
   - 目视零杂字后导出 **`1344×756` WebP（`quality=86, method=6`）**至 `assets/cover.webp`，在 `game.json` 写入 `"cover": "cover.webp"` 与第 1 节对应 `"theme"`，并补 `tests/test_server.py` 的加载与 `304` 断言（草稿暂缺封面时前端回退首篇路线图，无图则用 `theme` 渐变兜底）。
2. **无缝循环动态封面（默认标配）**：
   - 运行 `uv run --python 3.13 --with pillow python tools/generate_cover_video.py <game-slug> --prompt "..."`（`gflow video i2v --model veo-lite --aspect 16:9` 首尾同帧，约耗 `5` 点每日免费 Flow 额度），在 `game.json` 写入 `"coverVideo": "cover.mp4"`（桌面悬停播放、移动端省流量保持静态）。
3. **可选动态巡礼与站外短视频**：
   - 难点迷宫可在 `stages/<NN>.json` 的 `maps[]` 加 `"video": "stageXX-mapY.mp4"`；完结章可配 `"celebrationVideo": {"file", "poster", "title", "badge", "caption"}`。
   - 站外短视频分镜与 SRT 字幕可用 `tools/make_short_script.py <game-slug> <stage-id> --out-dir <dir>` 一键导出。

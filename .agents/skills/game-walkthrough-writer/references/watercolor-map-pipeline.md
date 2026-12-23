# 手绘水彩攻略图：出图、中文精校与 WebP 导出操作手册

本手册用于为「Patrick 的冒险手札」生成或替换与既有阶段视觉完全一致的 16:9 复古羊皮纸水彩路线图。

## 1. 出图渠道与构图参数

1. **默认首选：本机 `gflow-cli` 自动调用 Google Flow（`nano3` `16:9` 原生 2K）**：
   - **不消耗 Antigravity 生图配额，也不扣 Flow AI 抵用金**（使用用户个人 Google Flow 账号的每日图片配额；切勿传 `--provider gemini`）。
   - **第 1 步（环境与会话预检）**：
     - 将用户本地 bin 目录（Windows 为 `$env:USERPROFILE\.local\bin`，Linux/macOS 为 `~/.local/bin`）拼入当前会话 `PATH`，运行 `gflow credits user --json` 确认 `authenticated: true`（查询不扣费）。若本机未安装 `gflow` 或未登录，直接转入下方第 2 条降级协作模式。
     - 优先复用同一款游戏的 Flow 项目：通过 `gflow project list --json` 查找该游戏已有项目 ID，或用 `gflow project create --title "<project-name>" --json` 新建专用项目（切勿传位置参数；PowerShell 中勿用只读保留变量 `$pid` 接收 ID，改用 `$projId`），后续生图统一带 `--project <project_id>`。
   - **第 2 步（环境变量与防乱码规范）**：
     - `GFLOW_CLI_AGENT_CENTRIC_COMPOSER=1`：放行 Flow 新版 Agent-centric 编辑界面（`nano3` 16:9 走 UI 路径时必需，实测 0 抵用金消耗）。
     - `GFLOW_CLI_OUTPUT_DIR=<临时工作目录>`：指向当前对话 Artifact 的 `scratch/` 目录，再将 `--out-file` 放在该目录下，避免越界触发 `exit 13`（`SecurityError`）。
     - Windows PowerShell 5.1 传中文 Prompt 时，务必设置 `$env:PYTHONUTF8 = "1"` 与 `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`，并将 Prompt 写入 UTF-8 临时 `.txt` 文件后用 `Get-Content -Raw -Encoding UTF8` 读入变量再传给 `gflow`，彻底防止中文编码乱码。
   - **第 3 步（串行自动出图）**：
     - **同游戏续图（带风格参考图，推荐；实测可直接传 `.webp`）**：
       ```powershell
       gflow image i2i $prompt --ref "<同游戏已有成品图.webp>" --project "<project_id>" --model nano3 --aspect 16:9 --out-file "<scratch>\stage<NN>-map<K>.jpg" --json
       ```
     - **新游戏首张图（无参考图）**：
       ```powershell
       gflow image t2i $prompt --project "<project_id>" --model nano3 --aspect 16:9 --out-file "<scratch>\stage<NN>-map<K>.jpg" --json
       ```
     - **严格按 JSON 读取路径**：从 `--json` 返回的 `images[0].local_path` 获取实际落盘文件路径（Flow 返回 JPEG 时 `gflow` 会自动按 `.jpg` 保存，不要硬编码 `.png`）。原生输出为 `2720×1530`（2K 16:9），下载后直接进入第 2 节规范化与验收。
     - **串行与异常处理**：多张图必须**逐张串行生成**（避免并发多开 Chrome 窗口）。若遇 `exit 47`（`nano3` 2K 当日配额耗尽），可询问用户改用 `--model nano3 --resolution 1k` 或 `--model nano2`（`16:9` 支持无头直连，输出 `1376×768`）；若遇登录失效（`exit 3/8/12`）、WAF 拦截（`exit 10`）或人机验证，立即停止并通知用户，切入下方降级模式（绝不尝试绕过验证）。
2. **降级渠道：Google Flow 网页端半自动协作**：
   - 当当前环境无 `gflow`（如云端沙箱）、登录过期、配额受限或用户希望手动在网页端挑选抽卡时启用：
   - **第 1 步（输出 Prompt）**：在交付阶段文字攻略与交互总检查的同时，为本阶段每张图提供可直接一键复制的 **Google Flow Prompt**（明确标注序号 `stage<NN>-map1`、`stage<NN>-map2`…、比例 `16:9` 与风格参考图建议）。
   - **第 2 步（Flow 出图并上传）**：用户在浏览器打开 `flow.google.com`，比例设为 `16:9`、可选挂载既有攻略图（如 `stage04-map1.webp`）作风格参考，生成后将原图拖入对话上传（支持 PNG/JPG/WebP 及 1K/2K/4K 原图）。
   - **按需回退**：仅当用户明确要求「这次用内置模型直接生成」时，才改用 Antigravity 内置 `generate_image`（并把已有水彩图传入 `ImagePaths` 仅作为风格参考）。
3. **画幅与拆图原则**：统一使用 `16:9`（最终入库像素 `1344×756`）。按本阶段实际独立区域、迷宫楼层与标注密度灵活拆图（**不限 2 张，通常 1～4 张**，命名 `stage<NN>-map1.webp`、`stage<NN>-map2.webp`、`stage<NN>-map3.webp`…），以单图留白舒适、路线清晰、中文字不拥挤为原则，切勿强行把过多区域塞进同一张图。
4. **风格锁定与文字约束**：
   - 每份 Prompt 均须明确声明「严格继承参考图的 16:9 复古羊皮纸手绘水彩冒险地图画风：暖米色羊皮纸花纹边框、顶部米色丝带双语横幅、右上角复古指南针、暖红色数字圆标与暗红虚线推进箭头、左下角要点清单框；仅继承画风与版式，绝不复制参考图地形与内容」。
   - 每张图的标题、气泡标注、左下角要点清单均在 Prompt 中用引号逐字给出准确简体中文，严格核对与 `stages/<NN>.json` 中编号（蜘蛛、传闻、宝箱、谜题顺序）完全一致。
   - **隔离画面描述与文字标签**：避免在紧邻文字牌的位置堆砌形似标题的 4～6 字中文短语（如“璀璨花朵礼服”），并在 Prompt 末尾明确要求「仅绘制双引号内的文字，切勿将纯画面装饰描述词印成文字」，减少后续 Pillow 擦除成本。

## 2. 中文逐字核验与 Pillow 局部精校

AI 图像生成的小号中文字（约 12–16px）常见笔画粘连或错字；实践证明在 Flow 或编辑模型中为了改几个小字反复重抽整图既浪费额度又容易跑偏布局。推荐采用以下确定性精校流程：

1. **规范化与局部 2x 放大巡检**：先将 `gflow` 落盘或用户上传的原始高分辨率源图（如 `nano3` 2K `2720×1530`）按 `16:9` 高质量 `Image.LANCZOS` 缩放（若长宽比轻微偏差则居中无变形微裁）至目标画幅 **`1344×756`**；随后使用 Python `Pillow`（若环境无全局 `python3`/Pillow，在已安装 `uv` 的机器上直接用 `uv run --python 3.13 --with pillow python ...` 执行）对所有气泡框、路线副标题、左下角清单框裁切 2 倍放大并叠加像素坐标网格，保存至临时目录后逐字目视检查。若 2K 原图已零错字零粘连，直接跳过覆写进入第 3 节导出 WebP。
2. **仅在存在错字/粘连时局部覆写**：
   - **避免 WebP 代际劣化**：始终基于原始未二次有损压缩源图（`gflow` 输出的 2K 原图、用户上传原图或 Git 历史中的原始 `.png`/`.jpg`）进行精修后一次性导出 WebP，避免反复有损重压。
   - **纯色羊皮纸框内**：采样框内亮色背景像素的中位数 RGB，叠加微弱高斯纸纹（`sigma ≈ 1.5–1.8`）并做 1px 软边贴回，避免生硬色块；覆写多行清单框时下边界 `y1` 须比旧文本末行字脚多留 **5–8px**，彻底盖净残影。
   - **柔和渐变水彩底上**：对文本框上下干净边缘做纵向线性插值 + 微弱纸纹；若文本紧贴上方圆角徽章/边框，顶边采样像素明显暗于底边（RGB 三通道和差 `> 25`）时应自动回退采用底边干净色，防止把徽章阴影拖入文字底色。
   - **字体与抗锯齿**：优先使用简体中文粗黑体——Windows 本机用 `C:\Windows\Fonts\SourceHanSansCN-Bold.otf`（回退 `NotoSansSC-VF.ttf` / `msyhbd.ttc`），Linux 沙箱用 `NotoSansCJK-Bold.ttc`（TTC `index=2` 为 `Noto Sans CJK SC`）；暖深棕墨色约 `#342212`（`(52, 34, 18)`），在 **2 倍分辨率 RGBA 图层**绘制后用 `Image.LANCZOS` 下采样合成，获得丝滑印刷级字形。
3. **覆写后 2x 局部与整图双复检**：必须先查看覆写区域的 2 倍放大裁切图，再查看完整成品图，确认无文字贴边裁切、无底边旧字残影、无深色接缝。

## 3. 导出 WebP 与上线前验收

1. **统一导出 WebP**：将验收通过的成品保存为 `content/games/<game-slug>/assets/stage<NN>-map<1|2|3|...>.webp`，参数固定为：
   - `format="WEBP", quality=86, method=6`（1344×756 下通常约 200–250 KB，相对高画质 JPEG 节省 55%–73% 体积且 2x 放大文字边缘无肉眼劣化）。
2. **清理与同步引用**：
   - 删除被替换的旧 `.svg` / `.jpg` 文件。
   - 更新 `content/games/<game-slug>/stages/<NN>.json` 中的 `maps` 数组（标题格式 `图 1｜<区域名>手绘水彩图`、`图 2｜...`、`图 3｜...`）。
   - 若涉及 `tests/test_server.py` 中的资产文件名断言，同步更新。
   - 无需手动拼 `?v=` 查询参数：后端 `server/app.py` 的 `FileFingerprintCache` 会自动计算内容哈希、下发 `private, max-age=31536000, immutable` 强缓存与 `ETag`/`304`。

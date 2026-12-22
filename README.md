# 私密游戏全收集攻略库（Game Guides Hub）

专为多游戏分段 100% 全收集攻略打造的轻量自托管网站：
- **零外部依赖**：后端纯 Python 3.13 标准库 + SQLite (WAL)，前端零外网 CDN，手机与电脑瞬开。
- **全站私密访问**：PBKDF2-HMAC-SHA256 口令哈希 + 30 天 HttpOnly/Secure 会话 + IP 防爆破限速。
- **跨设备实时同步**：正文内联复选框、底部阶段总检查、侧栏全游戏 100% 汇总三处联动，多端自动增量同步。
- **内容与进度解耦**：所有游戏内容放在 `content/games/<slug>/`，勾选数据存在远端 `/data/guide/data/progress.db`，新增或修改攻略永不丢进度。

## 目录结构
- `server/app.py`：服务端程序
- `web/`：前端页面、样式与同步脚本
- `content/games/<game-id>/`：游戏元信息 (`game.json`)、阶段攻略 (`stages/*.json`) 与路线图 (`assets/*`)
- `deploy/`：systemd 服务配置、Caddy 示例片段、本地配置模板与一键发布脚本 (`publish.ps1`)
- `tests/test_server.py`：端到端自动化测试

## 配置与一键发布
1. 复制 `deploy/deploy.example.json` 为 `deploy/deploy.local.json`（已被 `.gitignore` 忽略），填入你的服务器地址和 SSH 密钥路径。
2. 当审核完新攻略并写入 `content/games/...` 后，在 PowerShell 中执行：
```powershell
powershell -ExecutionPolicy Bypass -File .\deploy\publish.ps1 -RestartService
```
该脚本仅同步 `server/`、`web/`、`content/`，**绝不覆盖**服务器 `/data/guide/data/` 下的数据库与口令文件。

## 在服务器修改专属口令
```bash
sudo -u guideweb /usr/bin/python3 /data/guide/app/server/app.py --data-dir /data/guide/data --set-passcode "你的新口令"
sudo systemctl restart guide-web.service
```

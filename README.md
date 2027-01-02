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

## ChatGPT MCP 接入（Streamable HTTP + OAuth 2.1）
服务端内置零依赖 MCP Streamable HTTP 端点（`/mcp`）与标准 OAuth 2.1 授权服务（PKCE S256 / DCR / CIMD / Refresh Token），兼容 ChatGPT Connectors / Developer Mode 与 Deep Research（`search` / `fetch`）：

1. 在 ChatGPT 设置中开启 **Developer Mode（开发者模式）**，进入 **Connectors / Apps → 新建自定义 MCP 连接**。
2. 填入服务端地址：`https://<你的攻略站域名>/mcp`，鉴权方式选择 **OAuth**。
3. 弹窗跳转至本站 `/oauth/authorize` 授权页后，输入攻略站专属口令（或复用已登录会话）点击「同意并授权」即可完成连接。
4. （可选）若经过多层反向代理，可在 systemd 服务中配置环境变量 `GUIDE_PUBLIC_ORIGIN=https://<你的攻略站域名>` 固定 OAuth 签发源。

### 可选：通过 CLI 签发静态 Bearer Token（供 API / 脚本直连）
默认不启用任何静态令牌，仅在需要给 OpenAI Responses API 或外部脚本直连时按需签发（库内仅存 SHA-256 哈希）：
```bash
# 签发读写令牌（加 --mcp-token-scope read 可仅限只读，--mcp-token-days 90 可设过期天数）
sudo -u guideweb /usr/bin/python3 /data/guide/app/server/app.py --data-dir /data/guide/data --create-mcp-token "openai-api"

# 查看全部静态令牌
sudo -u guideweb /usr/bin/python3 /data/guide/app/server/app.py --data-dir /data/guide/data --list-mcp-tokens

# 吊销指定令牌（按 ID 或名称）
sudo -u guideweb /usr/bin/python3 /data/guide/app/server/app.py --data-dir /data/guide/data --revoke-mcp-token "openai-api"
```

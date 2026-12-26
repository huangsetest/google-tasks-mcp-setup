# google-tasks-mcp-setup

在 Google Tasks 上完成 OAuth 授权并直接读写任务清单 —— **不需要常驻 MCP 服务进程**。

## 这个仓库解决什么问题

给 Google Tasks 加任务，网上常见的做法是装一个 MCP server 常驻运行。实际测试下来那条路坑很多：

| 尝试 | 结果 | 原因 |
|---|---|---|
| `workspace-mcp` stdio 模式 | 不触发授权 | 等 stdin，非交互环境收不到 |
| `--single-user` + HTTP | 回调成功但 token 不落盘 | token 绑在 MCP 会话内存 |
| `--single-user` + `MCP_ENABLE_OAUTH21=true` | 启动即报错 | 官方明确两者互斥 |
| OAuth2.1 多用户 + curl 手工模拟客户端 | `invalid transaction ID` | 事务状态与服务端不匹配 |
| 收 code 与换 token 分两个进程 | `invalid_grant: Missing code verifier` | PKCE verifier 只活在发起授权的 Flow 对象里 |
| **单进程收 code + 换 token** | ✅ 成功 | 关键修复 |

结论：**根本不需要 MCP 进程**。一次 OAuth 授权拿到 `token.json`，之后直接调 REST API，长期有效。

## 文件结构

```
SKILL.md                 技能说明（给 AI agent 读，含踩坑速查表）
scripts/tasks_auth.py    OAuth 授权（单进程，PKCE 安全）
scripts/tasks_cli.py     任务读写 CLI（list/lists/add/done/delete/clear）
```

## 快速开始

```bash
# 1. 启用 Tasks API（免费，需 Google Cloud 项目）
gcloud services enable tasks.googleapis.com --project YOUR_PROJECT_ID

# 2. 装依赖
uv venv .venv --python 3.11
uv pip install --python .venv/Scripts/python.exe google-auth-oauthlib google-api-python-client

# 3. 授权（后台跑，把输出里的 URL 发给用户）
export HTTPS_PROXY=http://127.0.0.1:PORT
.venv/Scripts/python.exe scripts/tasks_auth.py \
  --client-secret ~/.config/workspace-mcp/client_secret.json \
  --token-out ~/.config/workspace-mcp/token.json \
  --email you@gmail.com

# 4. 用
.venv/Scripts/python.exe scripts/tasks_cli.py add "去跑步" --due 2026-12-27
.venv/Scripts/python.exe scripts/tasks_cli.py list
```

## 三个必须知道的坑

1. **PKCE 必须同进程** — 收 code 和 `fetch_token` 要在同一个 Python 进程、同一个 `Flow` 对象内完成，否则 `Missing code verifier`。
2. **必须显式传代理** — `httplib2` / `googleapiclient` 不读 `HTTPS_PROXY`。用 `requests` + `google.auth.transport.requests`。
3. **Tasks API 要单独启用** — 项目启用了 Gmail API 不代表 Tasks 可用，缺了直接 403。

## 依赖的凭据类型

需要 **Desktop app（`installed`）** 类型的 OAuth client JSON。Web application 类型需要把 `http://localhost:8088/oauth2callback` 加进 Authorized redirect URIs。

## 安全

- 不打印、不记录 access_token / refresh_token / client_secret
- `token.json` 权限 600，勿提交仓库
- 授权 URL 一次性有效，进程被杀后需重新生成

## License

MIT

---
name: google-tasks-mcp-setup
description: 在 Google Tasks 上完成 OAuth 授权并直接读写任务清单，不依赖任何 MCP 进程常驻。覆盖 gcloud 启用 Tasks API、Desktop app 凭据复用、单进程 loopback 授权（PKCE 必须同进程）、HTTP(S)_PROXY 代理穿透、任务增删改查。当用户要往 Google Tasks 加任务、列清单、标记完成、清理任务，或排查 tasks.googleapis.com 403 / invalid_grant / Missing code verifier / WinError 10060 时使用。
agent_created: true
---

# Google Tasks 授权与读写

## 0. 核心结论（先读这段，能省一小时）

| 事实 | 说明 |
|---|---|
| **不需要常驻 MCP 服务** | 直接用 REST API + 本地 OAuth token 即可，一次授权长期有效 |
| **收 code 和换 token 必须在同一进程** | PKCE 的 `code_verifier` 只存在于发起 `authorization_url()` 的 Flow 对象里，跨进程必报 `invalid_grant: Missing code verifier` |
| **必须显式传代理** | `httplib2` / `googleapiclient` **不读** `HTTPS_PROXY` 环境变量；用 `google.auth.transport.requests` + `requests` 才能走代理 |
| **Tasks API 要单独启用** | 项目启用了 Gmail API **不代表** Tasks 可用，缺了会报 403 |

## 1. 前置检查

```bash
gcloud version
gcloud auth list --filter=status:ACTIVE --format="value(account)"
```

拿到可用的 gcloud 账号和**项目 ID**（下面用 `PROJECT_ID` 占位）。

## 2. 确认 Desktop app 类型凭据

需要一个 **Desktop app（`installed` 类型）** 的 OAuth client JSON。复用已有 Gmail MCP 的即可：

```bash
# 常见位置
~/.gmail-mcp/gcp-oauth.keys.json
~/.config/workspace-mcp/client_secret.json
```

校验 JSON 顶层键必须是 `installed`，且 `client_id` 以 `.apps.googleusercontent.com` 结尾：

```bash
python -c "
import json
d = json.load(open(r'C:\Users\<USER>\.config\workspace-mcp\client_secret.json'))
print('keys:', list(d.keys()))
print('ok:', d.get('installed', {}).get('client_id', '').endswith('.apps.googleusercontent.com'))
"
```

如果用的是 **Web application** 类型，必须把回调地址 `http://localhost:8088/oauth2callback` 加进 Authorized redirect URIs，否则会 `redirect_uri_mismatch`。

## 3. 启用 Tasks API（云端变更，先给用户看命令并等「确认」）

```bash
gcloud services enable tasks.googleapis.com --project <PROJECT_ID>
```

- 免费、不要求绑定结算账号
- 可回滚：`gcloud services disable tasks.googleapis.com --project <PROJECT_ID>`
- 生效 10–60 秒
- 验证：`gcloud services list --enabled --project <PROJECT_ID> | grep tasks`

## 4. 安装依赖（独立虚拟环境，别污染主环境）

```bash
uv venv <VENV_DIR> --python 3.11
uv pip install --python <VENV_DIR>/Scripts/python.exe google-auth-oauthlib google-api-python-client
```

Linux/macOS 路径是 `<VENV_DIR>/bin/python`。

## 5. 执行授权（关键：单进程）

```bash
export HTTPS_PROXY=http://127.0.0.1:<PORT>
export HTTP_PROXY=http://127.0.0.1:<PORT>
<VENV_DIR>/Scripts/python.exe scripts/tasks_auth.py \
  --client-secret "C:\Users\<USER>\.config\workspace-mcp\client_secret.json" \
  --token-out "C:\Users\<USER>\.config\workspace-mcp\token.json" \
  --email user@gmail.com \
  --port 8088
```

脚本行为：

1. 生成授权 URL，写入 `<TEMP>/gtasks_auth_url.txt`，打印 `URL_WRITTEN`
2. 在 `localhost:8088` 阻塞等待回调（超时 900 秒）
3. **同一进程内**用 `flow.fetch_token(code=...)` 换 token
4. 写入 `token.json`，打印 `TOKEN_SAVED`

**把它作为后台任务启动**，然后把 `gtasks_auth_url.txt` 里的完整链接发给用户。

### 浏览器端操作顺序（用 browser-skill 或让用户手点）

| 顺序 | 页面 | 动作 |
|---|---|---|
| 1 | `Google hasn't verified this app` | 点 **Continue** |
| 2 | 账号选择 | 选目标账号 |
| 3 | `Select what ... can access` | 点 **Select all**，再点 **Continue** |
| 4 | 回调成功页 | 出现 `OK - authorization complete` 即完成 |

**注意**：每一步点击前都要 `cooperate sync` 一次，否则报 `control context no longer belongs`。

## 6. 调用 API（必须显式传代理）

```bash
export HTTPS_PROXY=http://127.0.0.1:<PORT>
export HTTP_PROXY=http://127.0.0.1:<PORT>
<VENV_DIR>/Scripts/python.exe scripts/tasks_cli.py list
<VENV_DIR>/Scripts/python.exe scripts/tasks_cli.py add "去跑步" --due 2026-12-27 --notes "明天的运动安排"
<VENV_DIR>/Scripts/python.exe scripts/tasks_cli.py done <TASK_ID>
<VENV_DIR>/Scripts/python.exe scripts/tasks_cli.py clear
```

## 7. 报错速查

| 报错 | 根因 | 解法 |
|---|---|---|
| `invalid_grant: Missing code verifier` | 收 code 与换 token 不在同一进程 | 用 `tasks_auth.py`（单进程） |
| `invalid transaction ID` | 手工 curl 模拟 MCP 客户端，事务状态对不上 | 别模拟 MCP 客户端，直接走 `Flow` |
| `403 Google Tasks API has not been used in project X` | 项目没启用 Tasks API | 第 3 步启用 |
| `WinError 10060` / `TimeoutError` | 没走代理，直连 Google 超时 | 设 `HTTPS_PROXY` 并用 `requests` |
| `redirect_uri_mismatch` | client 类型是 Web app 且回调未登记 | 加 `http://localhost:8088/oauth2callback` 或换 Desktop app |
| `invalid_scope` | OAuth 同意屏幕没声明 tasks scope | 控制台补 scope，或换 Desktop app 走测试用户模式 |
| `access_denied` | 用户点了拒绝，或账号不在测试用户列表 | 重发链接 / 加测试用户 |

## 8. 安全清单

- 不打印、不记录 `access_token` / `refresh_token` / `client_secret`
- `token.json` 权限设 600，不进 Git
- 授权 URL 一次性有效，进程被杀后必须重新生成
- 所有云端变更（启用 API、改 IAM）先展示完整命令 + 影响，等用户回「确认」

## 9. 标准执行清单

1. `gcloud auth list` 确认账号 → 确认 `PROJECT_ID`
2. 确认凭据是 `installed` 类型
3. 启用 `tasks.googleapis.com`（等用户确认）
4. `uv venv` + 装依赖
5. 后台跑 `tasks_auth.py`，发链接，盯浏览器走完 4 步
6. `TOKEN_SAVED` 后跑 `tasks_cli.py` 验证
7. 回写结果给用户（任务标题、截止日、清单名）

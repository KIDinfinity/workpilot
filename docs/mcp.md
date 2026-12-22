# WorkPilot MCP 集成

> 在 VS Code / Cursor / Claude Desktop 中直接查询团队知识库与仓库；WorkPilot Agent 也能反向调用外部 MCP 工具（`ext.fs.*`）。

本文读者是「第一次接触 WorkPilot 的开发者」：先给能复制的配置，再讲原理与安全边界。

## 1. 能做什么

WorkPilot 通过 MCP（Model Context Protocol）把能力标准化输出给任意 MCP Host：

- 在 IDE 里直接提问，回答带**段落级引用**，知识不足时**明确拒答**；
- 读取 Gitea 仓库中的文件原文（如团队规范、README）；
- 反过来，WorkPilot 的 Agent 也能接入外部 MCP Server（当前仅官方 filesystem 的只读工具，命名空间 `ext.fs.*`）。

## 2. 工具清单（MCP Server 暴露）

MCP Server 是**薄适配层**：独立 uv 项目 `apps/mcp-server`，只通过 HTTP 调 WorkPilot API，不 import 任何后端代码。

| 类型 | 名称 | 权限 | 输入 | 输出 | 调用的 API |
| --- | --- | --- | --- | --- | --- |
| tool | `kb_search` | read | `query`, `top_k`(1–10) | 带来源与分数的片段 | `POST /v1/kb/search` |
| tool | `kb_ask` | read | `question` | 带引用编号 `[n]` 的答案 | `POST /v1/kb/ask` |
| tool | `gitea_repo_read` | read | `repo`(`owner/repo`), `path` | 文件文本 | `POST /v1/tools/invoke` |
| resource | `workpilot://docs/{doc_id}` | read | `doc_id` | 该文档全部 chunk 原文 | `GET /v1/kb/docs/{doc_id}/chunks` |
| prompt | `research_brief` | — | `topic` | 「研究简报」任务模板 | 仅本地模板 |

> 后端 `POST /v1/tools/invoke` 还有一层白名单 `MCP_EXPOSED = {gitea_repo_read, gitea_issue_read}`，且要求 `permission == "read"`，双重校验，任一配置失误也不会暴露写操作。

## 3. 快速配置

前置：WorkPilot API 已在本机运行（默认 `http://127.0.0.1:8000`），MCP Server 依赖已 `uv sync`。

### 3.1 VS Code（`.vscode/mcp.json`，顶层 `servers`）

仓库自带 `.vscode/mcp.json.example`，复制为 `.vscode/mcp.json` 即可（`${input:...}` 运行时输入 token，不落盘）：

```jsonc
{
  "servers": {
    "workpilot": {
      "type": "stdio",
      "command": "uv",
      "args": ["--directory", "${workspaceFolder}/apps/mcp-server", "run", "server.py"],
      "env": { "WORKPILOT_API_URL": "http://127.0.0.1:8000" }
    },
    "workpilot-http": {
      "type": "http",
      "url": "http://127.0.0.1:8100/mcp",
      "headers": { "Authorization": "Bearer ${input:workpilot-mcp-token}" }
    }
  },
  "inputs": [
    { "type": "promptString", "id": "workpilot-mcp-token", "password": true }
  ]
}
```

启用后：Copilot Chat → Agent 模式 → 工具列表可见 `workpilot`（或 `workpilot-http`）下的 `kb_search` / `kb_ask` / `gitea_repo_read`。

### 3.2 Cursor（`.cursor/mcp.json`，顶层 `mcpServers`）

Cursor 的配置键名与 VS Code 不同：顶层用 `mcpServers`（VS Code 用 `servers`），格式与 Claude Desktop 一致：

```jsonc
{
  "mcpServers": {
    "workpilot": {
      "command": "uv",
      "args": ["--directory", "/绝对路径/workpilot/apps/mcp-server", "run", "server.py"],
      "env": { "WORKPILOT_API_URL": "http://127.0.0.1:8000" }
    }
  }
}
```

> Cursor 不支持 VS Code 的 `${input:...}` 运行时输入变量；本地 stdio 无需 token，若走 HTTP 请把 `MCP_HTTP_TOKEN` 写入 `~/.cursor/mcp.json` 之外的环境（如 shell profile），不要提交 token。

### 3.3 Claude Desktop（`~/Library/Application Support/Claude/claude_desktop_config.json`，顶层 `mcpServers`）

```jsonc
{
  "mcpServers": {
    "workpilot": {
      "command": "uv",
      "args": ["--directory", "/绝对路径/workpilot/apps/mcp-server", "run", "server.py"],
      "env": { "WORKPILOT_API_URL": "http://127.0.0.1:8000" }
    }
  }
}
```

配置后重启 Claude Desktop，输入框中 `🔌` 图标即可看到 `workpilot` 工具。

### 3.4 HTTP 模式（streamable HTTP）

```bash
cd ~/lab/workpilot/apps/mcp-server
export WORKPILOT_API_URL=http://127.0.0.1:8000
export MCP_HTTP_TOKEN="$(openssl rand -hex 32)"   # ≥32 字符，否则拒绝启动
uv run server.py --transport http                 # 默认 127.0.0.1:8100/mcp
```

环境变量：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `WORKPILOT_API_URL` | `http://127.0.0.1:8000` | WorkPilot API 地址 |
| `WORKPILOT_API_TOKEN` | 空 | API 鉴权 token（本地 dev 可空） |
| `WORKPILOT_TIMEOUT` | `60` | 单次 HTTP 超时（秒） |
| `MCP_HTTP_HOST` | `127.0.0.1` | HTTP 监听地址（默认仅本机） |
| `MCP_HTTP_PORT` | `8100` | HTTP 监听端口 |
| `MCP_HTTP_TOKEN` | 空 | Bearer token，`<32` 字符时 fail-fast 拒绝启动 |

## 4. 安全说明

1. **默认 stdio**：仅本机子进程通信，不监听任何端口；HTTP 模式默认只监听 `127.0.0.1`。
2. **强制 token**：HTTP 模式 `MCP_HTTP_TOKEN` 长度 `< 32` 直接拒绝启动（fail-fast），鉴权用 `hmac.compare_digest` 常量时间比较，失败返回 `401 + WWW-Authenticate: Bearer`。
3. **只读默认**：MCP 不暴露任何 write 工具；后端 `/v1/tools/invoke` 白名单 + `permission == "read"` 双重校验，写工具一律 403。
4. **写操作与 MCP 隔离**：写操作（如创建 Issue）只能在 WorkPilot Agent 内经人工审批（HITL）执行，不经 MCP 通道。
5. **外部工具默认拒绝**：外部 MCP 工具按白名单 `FS_READ_ONLY` 注册为 `ext.fs.*`，未知/写工具不注册；输出一律标记为不可信数据（`untrusted=True`），防间接注入。
6. **token 不进仓库**：VS Code 用 `${input:...}` 运行时输入；`.env` 已 gitignore，`.vscode/mcp.json.example` 不含真实 token。
7. **不要暴露公网**：MCP HTTP 端口不要直接暴露到公网；如需远程，经 Caddy 反代 + basic auth + token（当前部署为 IP + HTTP，域名/TLS 后续按需启用）。

## 5. MCP Client（外部工具 → WorkPilot）

WorkPilot Agent 侧：`MCP_FS_ROOT=<公开目录>` 启用官方 filesystem MCP Server，只注册只读工具为 `ext.fs.*`（`read_text_file` / `list_directory` / `search_files` 等），写工具（write/edit/move/create）不注册。

实现见 `apps/api/app/tools/mcp_client.py`：`MCPToolset.start()` 拉起子进程并 `initialize()`，按白名单 `select_tools()` 过滤后 `registry.register_external()` 注册（命名空间 `ext.fs.` + `untrusted=True`）；`aclose()` 在 FastAPI lifespan 同一协程释放。

## 6. 排障

| 现象 | 处理 |
| --- | --- |
| Host 里看不到 workpilot 工具 | 确认 `uv sync` 已跑；stdio 模式 `server.py` 有任何 `stdout` 输出都会破坏协议，日志只写 `stderr` |
| Copilot 没调用 workpilot 工具 | 提问中显式写「用 workpilot」，或在 Chat 输入 `#kb_ask` 引用工具 |
| HTTP 模式返回 401 | `MCP_HTTP_TOKEN` 未设或 `<32` 字符（启动即报错）；请求头应为 `Authorization: Bearer <token>` |
| `gitea_repo_read` 报 403 | 仓库不在 `GITEA_READ_REPOS` 白名单，或工具名不在 `MCP_EXPOSED`；写工具不会暴露 |
| `ext.fs.*` 未注册 | `MCP_FS_ROOT` 未设（留空 = 不注册外部工具）；或工具名不在 `FS_READ_ONLY` 白名单 |
| 外部工具输出异常 | 输出被标记 `untrusted=True`，Agent 会当作不可信数据处理；检查 `mcp_client.py` 白名单是否包含该工具 |

## 7. 更多

- 设计决策：[ADR 0007 · MCP Server 作为 HTTP 适配层](adr/0007-mcp-adapter.md)
- MCP Server 源码与 README：`apps/mcp-server/`
- 官方资料：https://modelcontextprotocol.io/ （Security Best Practices）、https://code.visualstudio.com/docs/copilot/chat/mcp-servers

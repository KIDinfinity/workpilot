# ADR-0007：MCP Server 作为 HTTP 适配层（不 import 后端代码）

- 状态：已接受 · 日期：2026-12-23 · 关联：M8.1、M8.2

## 背景

W13 需要把 WorkPilot 的能力接入 IDE（VS Code / Cursor / Claude Desktop），并让 WorkPilot Agent 反向接入外部 MCP Server。MCP Server 的实现有两条路：

1. **直接 import 后端代码**：在同一个进程里复用 `app.rag` / `app.tools`，省一跳网络。
2. **独立进程 + HTTP 调 API**：MCP Server 是薄适配层，只通过 `POST /v1/kb/*`、`POST /v1/tools/invoke` 调 WorkPilot API。

## 决策

采用**独立 uv 项目 `apps/mcp-server`，只通过 HTTP 调 WorkPilot API**：

- 只暴露 read 工具（`kb_search` / `kb_ask` / `gitea_repo_read`），写工具一律不暴露；
- stdio 与 streamable-http 两种传输（`--transport stdio|http`）；
- HTTP 模式加 Bearer 鉴权中间件（`MCP_HTTP_TOKEN`，`<32` 字符拒绝启动）；
- MCP Client 侧（`apps/api/app/tools/mcp_client.py`）对称地只注册外部只读工具为 `ext.fs.*`。

## 理由

- **复用后端权限/审计/超时**：MCP 只调 API，权限（白名单 + `permission==read`）、审计、超时、截断全部走既有链路，不在 MCP 层另起一套。
- **依赖隔离**：MCP Server 只需 `mcp` + `httpx` + `uvicorn`，不拖入 RAG/Qdrant/MinIO 的依赖，可单独分发、单独升级。
- **安全边界清晰**：进程隔离 + 网络隔离，即便 MCP Server 被攻破，也无法触达数据库/对象存储，只能按 API 契约读。
- **API 契约即边界**：IDE Host 的工具确认 ≠ WorkPilot 的审批流与审计，写操作只在有 HITL 与审计的 Agent 内执行。

## 代价

- 多一跳本机网络（< 1 ms，可忽略）；需要维护一份 API 契约（`/v1/kb/*`、`/v1/tools/invoke`）。

## 备选方案

1. **直接 import**：拒绝 —— 耦合后端、易绕过权限，且把 Qdrant/MinIO 依赖拉进 MCP 进程。
2. **OAuth 完整授权**：推迟 —— 单用户自托管场景静态 Bearer token 足够；多用户（W19 认证后）再评估 OAuth，已记 Backlog。

## 后果

- **收益**：可复现的 IDE 接入（3 种 Host 配置文档 `docs/mcp.md`）；「只读默认 + 审批写」成为对外承诺，可直接用于 P2 作品集与产品页。
- **代价**：维护 API 契约；HTTP 模式的 token 管理与排障成本。

## 回退方案

MCP Server 是纯增量（薄适配层），移除它不影响 WorkPilot 主流程；`apps/mcp-server` 可整体删除回退到「仅浏览器使用」。

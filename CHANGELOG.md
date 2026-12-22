# Changelog

本文件自 v0.9.0 起维护；更早版本仅以 git tag 标记，未回填 changelog。

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [v0.9.0] - 2026-12-23

### 新增
- **MCP Server（stdio + streamable HTTP）**：独立 uv 项目 `apps/mcp-server`，暴露 3 个只读工具（`kb_search` / `kb_ask` / `gitea_repo_read`）、1 个 resource（`workpilot://docs/{doc_id}`）、1 个 prompt（`research_brief`），只通过 HTTP 调 WorkPilot API。
- **HTTP 鉴权**：`MCP_HTTP_TOKEN`（≥32 字符，否则拒绝启动）+ `hmac.compare_digest` 常数时间比较 + 401 `WWW-Authenticate: Bearer`；默认仅监听 127.0.0.1:8100。
- **MCP Client（外部工具）**：`apps/api/app/tools/mcp_client.py` 以 `ext.fs.*` 命名空间只注册外部 filesystem 只读工具，输出标记 `untrusted`。

### 文档
- 新增 `docs/mcp.md`：MCP 集成指南（3 种 Host 配置 + 安全说明 + 排障）。
- 新增 `docs/adr/0007-mcp-adapter.md`：MCP Server 作为 HTTP 适配层的决策记录。
- `README.md` 增加「MCP（IDE 集成）」小节并补全 ADR 索引（0006 / 0007）。

### 安全
- 只读默认 + 后端 `/v1/tools/invoke` 白名单（`MCP_EXPOSED`）+ `permission==read` 双重校验；写操作仅在 Agent 内经人工审批执行。

# WorkPilot MCP Server（stdio）

基于官方 MCP Python SDK（FastMCP）实现的 WorkPilot MCP Server。作为**薄适配层**，只通过 HTTP 调用 WorkPilot API，不 import 任何后端代码。

## 用途

让任意支持 MCP 的 Host（Claude Desktop、Cursor、自研 Agent 等）以 stdio 方式接入 WorkPilot 的能力。本服务只读暴露：

| 类型     | 名称                          | 说明                                   |
| -------- | ----------------------------- | -------------------------------------- |
| tool     | `kb_search`                   | 知识库原文片段检索                     |
| tool     | `kb_ask`                      | 知识库带引用问答（知识不足时拒答）     |
| tool     | `gitea_repo_read`             | 读取 Gitea 仓库中的文件（`owner/repo`）|
| resource | `workpilot://docs/{doc_id}`   | 按文档 id 取回全部 chunk 原文          |
| prompt   | `research_brief`              | 「研究简报」任务模板                   |

**安全边界**：写工具（如 `gitea_issue_create`）一律不暴露；后端 `/v1/tools/invoke` 对写工具 100% 拒绝（403）。

## 环境变量

| 变量                 | 默认值                | 说明                               |
| -------------------- | --------------------- | ---------------------------------- |
| `WORKPILOT_API_URL`  | `http://127.0.0.1:8000` | WorkPilot API 地址                |
| `WORKPILOT_API_TOKEN`| （空）                | API 鉴权 token（本地 dev 可空）    |
| `WORKPILOT_TIMEOUT`  | `60`                  | 单次 HTTP 请求超时（秒）           |

## 本地运行

```bash
cd apps/mcp-server
uv sync                      # 安装依赖（已配置清华镜像）
export WORKPILOT_API_URL=http://127.0.0.1:8000
uv run server.py             # 直接跑 stdio（无任何 stdout 输出）
```

## Inspector 调试

```bash
cd apps/mcp-server
uv run mcp dev server.py
# 或：npx @modelcontextprotocol/inspector uv --directory "$PWD" run server.py
```

浏览器打开终端打印的地址 → Connect → Tools → List Tools，即可逐个调用三个工具。

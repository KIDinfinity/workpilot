# WorkPilot

> 一个可私有部署的「研发工作 AI 助手平台」：接入团队/个人研发知识，用带引用的 RAG 回答问题，
> 用可审批的 Agent 调用工具完成高频研发工作流，并通过 MCP 嵌入 IDE；自带评测、可观测、安全护栏和一键部署。

## 功能

v0.1（LLM 接入层）：

- [x] 多供应商 LLM Gateway（当前接入 `deepseek`，由 `LLM_PROVIDER` 切换），统一超时 / 重试 / 错误码
- [x] 结构化输出：JSON Schema 校验，校验失败按统一错误 `structured_output_failed` 返回
- [x] 流式输出：SSE（`token` / `done` / `error`），记录 TTFT
- [x] token 用量与成本核算（按 `PRICE_*` 计价，币种 `PRICE_CURRENCY`）
- [x] prompt 版本化：`prompts/<name>.v<N>.md`，响应回带 prompt ref
- [x] 研发问答 `/v1/ask`（带来源声明 `source_note`）与 `/v1/ask/stream`
- [x] 冒烟评测：题集 + 一键 runner + Markdown 报告 + badcase 库

后续能力见「路线图」。

## 架构

<mermaid 图或链接 docs/architecture.md>

## 快速开始

make bootstrap # 复制 .env、检查依赖
make up # 启动依赖服务
make dev # 本地开发

## 目录

见 PROJECT_STANDARD.md §1

## 常用命令

make help

## 配置

所有键见 .env.example；真实值只放 .env（不提交）

## v0.1 能力与 API

### 接口一览

| 方法 | 路径 | 说明 | 结构化 |
| ---- | ---- | ---- | ------ |
| POST | `/v1/ask` | 研发问答，返回结构化答案 + 来源声明 + 用量 + 成本 | ✅ |
| POST | `/v1/ask/stream` | 同上，SSE 流式 | ❌（纯文本；统计量在 `done` 事件） |
| POST | `/v1/structured/answer` | 通用结构化问答 | ✅ |
| POST | `/v1/structured/breakdown` | 任务拆解 | ✅ |
| POST | `/v1/chat` | 原生对话，返回 `content` | ❌ |
| POST | `/v1/chat/stream` | 原生对话流式 | ❌ |
| GET | `/health` | 健康检查 | — |

### `POST /v1/ask`

```bash
curl -s http://localhost:8000/v1/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"React 中 useEffect 依赖数组为空时什么时候执行？"}'
```

```json
{
  "answer": {
    "answer": "结论：依赖数组为空数组（[]）时，useEffect 的回调只在组件首次挂载后执行一次……",
    "key_points": ["空依赖数组 → 仅在挂载后执行一次", "返回的清理函数 → 仅在卸载时执行一次"],
    "confidence": "high",
    "needs_more_context": false
  },
  "source_note": "来源：模型通用知识（未接入知识库）",
  "prompt": "qa_answer.v0",
  "usage": { "prompt_tokens": 347, "completion_tokens": 356, "total_tokens": 703, "cache_hit_tokens": 128 },
  "cost": 0.001646,
  "latency_ms": 2499,
  "request_id": "9aed0b18a30b"
}
```

`source_note` 是 v0.1 的**限制声明**：本版本没有知识库，答案全部来自模型的通用知识。
问团队 / 项目内部问题时会返回 `confidence: "low"` + `needs_more_context: true`，具体案例见 `eval/badcases/badcases.md`。

### `POST /v1/ask/stream`

```bash
curl -N -s http://localhost:8000/v1/ask/stream \
  -H 'Content-Type: application/json' \
  -d '{"question":"FastAPI 里可选查询参数怎么写？"}'
```

事件序列：`token`（增量文本，多次）→ `done`（`source_note` / `usage` / `cost` / `latency_ms` / `ttft_ms`）。
出错时只推 `error` 事件，不泄露上游错误细节。

**已知缺陷（BC-009）**：流式版复用同一份 `qa_answer.v0` prompt，而该 prompt 里有「`confidence` 设为 low / `needs_more_context` 设为 true」这类**结构化字段**指令；
流式输出不走结构化校验，模型会把字段名当正文写出来。修复计划见 `eval/badcases/badcases.md`（W4 拆分 prompt）。

### 成本

按 `.env` 的 `PRICE_*` 计价，币种由 `PRICE_CURRENCY` 决定；测算见 `apps/api/app/llm/pricing.py`。
未配置价格时响应里的 `cost` 为 `null`。

### Prompt 版本

模板放在 `prompts/<name>.v<N>.md`，YAML front matter 记录 `id` / `version` / `model` / `changelog`；
响应中的 `prompt` 字段即「名称.版本」。模板有 `lru_cache`，改完需重启服务。

## 评测

冒烟评测（v0.1，10 题；需服务已启动）：

```bash
uv run --project apps/api python eval/runners/run_smoke.py           # 报告名用当天日期
uv run --project apps/api python eval/runners/run_smoke.py 20261015  # 指定日期戳
```

产物：

| 路径 | 内容 | 入库 |
| ---- | ---- | ---- |
| `eval/datasets/smoke_v0.jsonl` | 冒烟题集（`public` / `private` / `out_of_scope`） | ✅ |
| `eval/reports/<日期>-smoke-v0.1.md` | 汇总报告（摘要 / 置信度 / 延迟 / 成本 / 人工判定列） | ✅ |
| `eval/runs/<日期>-smoke-v0.1.jsonl` | 逐题完整输出 | ❌（gitignore） |
| `eval/badcases/badcases.md` | badcase 库，每条含期望与修复思路 | ✅ |

最新一轮 `20261015`：成功 10/10，平均延迟 1816 ms，总成本 ¥0.011937，`low` 置信占比 40%。

单元测试（不调真实 LLM；`pythonpath` 相对 `apps/api`，必须在 `apps/api` 下执行）：

```bash
cd apps/api && uv run pytest -m "not llm" -q
```

## 部署

见 docs/runbook.md

## 路线图

| 版本      | 内容                                                  | 状态   |
| --------- | ----------------------------------------------------- | ------ |
| v0.0      | 仓库骨架 + 规范 + 模板                                | ✅     |
| v0.1      | LLM Gateway：结构化输出 / 流式 / 成本 / CLI           | ✅ W2–3 |
| v0.2–v0.4 | RAG MVP → 评测优化 → Web Console                      | W4–6   |
| v0.5      | P1：Knowledge 云端可访问                              | W7–8   |
| v0.6–v1.0 | Tools / Agent / Memory / HITL / MCP / Agent Eval → P2 | W9–16  |
| v1.1–v2.0 | 场景包 / 多空间 / 安全 / 回归 / 在线 Demo → P3        | W17–23 |

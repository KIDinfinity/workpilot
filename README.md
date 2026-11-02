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

## v0.2（2026-10-22）· RAG MVP

- 能力：md/pdf/html 导入 → 标题感知分块 → bge-m3 → Qdrant；`/v1/kb/ask`（引用 + 拒答）、`/v1/kb/ask/stream`、`/v1/kb/search`、`/v1/kb/docs`
- 语料：49 篇 / 1077 分块（来源与许可见 `docs/product/corpus-sources.md`）
- 种子集 20 题：来源命中 13/15，库外拒答 5/5，人工正确 16/20（`eval/reports/20261022-rag-v0.2.md`）
- 对比 v0.1：私有知识题 从「拒答/编造」→ BC-004 已正确引用、BC-001/003 召回排序靠后、BC-002/005/006 数据缺失（详见 `eval/badcases/badcases.md`）
- 已知问题：见 `eval/badcases/badcases.md`（open 10 条）

## v0.3（2026-10-28）· LLM-as-a-judge 与 Badcase 回归

- 评测集 50 题，10 条由人工标注校准；Judge 正确性一致率 90%（忠实度 / 引用一致率各 90%）。
- `qa_answer.v2` 要求覆盖问题中的要点；dense 默认阈值定为 `0.52`，保留低分库内候选以减少误拒。
- 完整逐题结果、上下文与配置快照：[`eval/reports/20261028-rag-v0.3.md`](eval/reports/20261028-rag-v0.3.md)。

| 指标 | 基线（2026-10-23） | v0.3（2026-10-28） |
| ---- | ----: | ----: |
| hit@5 / MRR | 0.921 / 0.789 | 0.921 / 0.789 |
| 库外拒答正确率 | 1.000 | 1.000 |
| 库内误拒率 | 0.132 | 0.053 |
| 正确性均值（0–1） | — | 0.850 |
| 忠实度 yes / 引用正确率 | — | 1.000 / 1.000 |
| 回答 P95 | 2280 ms | 2708 ms |
| 总评测成本 | ¥0.040968 | ¥0.101336 |

发布状态：改动尚未提交，按当前任务要求未创建 tag 或 push。

### KB API 一览

| 方法 | 路径 | 说明 |
| ---- | ---- | ---- |
| POST | `/v1/kb/search` | 检索 top-k，返回 `score/source/section` |
| POST | `/v1/kb/ask` | 带 `[n]` 引用回答，含 `citations`；库外拒答 `refused=true` |
| POST | `/v1/kb/ask/stream` | 先推 `retrieved` 再流式 `token`，`done` 含 citations |
| GET | `/v1/kb/docs` | 文档列表与分块数 |

```bash
# 库内（带引用）
curl -s localhost:8000/v1/kb/ask -H 'Content-Type: application/json' \
  -d '{"question":"给 WorkPilot 打版本 tag 有什么约束？"}'
# 库外（拒答）
curl -s localhost:8000/v1/kb/ask -H 'Content-Type: application/json' \
  -d '{"question":"Kubernetes 的 HPA 怎么配置？"}'
```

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

RAG 种子集（v0.2，20 题；需服务已启动）：

```bash
uv run --project apps/api python scripts/run_kb_smoke.py
# 产物：eval/reports/<日期>-rag-v0.2.md + eval/runs/<日期>-rag-v0.2.jsonl
```

## 部署

见 docs/runbook.md
      | RAG MVP：导入 → 分块 → 检索 → 带引用回答 / 拒答       | ✅ W4   |
| v0.3–v0.4 | 评测优化（hybrid/rerank）→ Web Console                | W5
## 路线图

| 版本      | 内容                                                  | 状态   |
| --------- | ----------------------------------------------------- | ------ |
| v0.0      | 仓库骨架 + 规范 + 模板                                | ✅     |
| v0.1      | LLM Gateway：结构化输出 / 流式 / 成本 / CLI           | ✅ W2–3 |
| v0.2–v0.4 | RAG MVP → 评测优化 → Web Console                      | W4–6   |
| v0.5      | P1：Knowledge 云端可访问                              | W7–8   |
| v0.6–v1.0 | Tools / Agent / Memory / HITL / MCP / Agent Eval → P2 | W9–16  |
| v1.1–v2.0 | 场景包 / 多空间 / 安全 / 回归 / 在线 Demo → P3        | W17–23 |

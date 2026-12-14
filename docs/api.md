# API

## Agent Run（SSE）— Day38

`POST /v1/agent/run`：发起一次研究 Agent 运行，以 SSE 流式返回全部步骤事件，
并把运行落库（`AgentRun` / `AgentStep`）。`GET /v1/agent/runs/{run_id}` 按
`run_id` 回放。

### 请求

```bash
curl -N http://127.0.0.1:8000/v1/agent/run \
  -H 'Content-Type: application/json' \
  -d '{"task":"调查：公司内部对远程办公的政策"}'
```

### SSE 事件封装

每个事件一条 `data:`，形如：

```
data: {"type":"plan","run_id":"...","seq":1,"data":{...},"usage":{...},"ts":"..."}
```

`type` 取值：`plan` / `step_start` / `tool_call` / `tool_result` / `decision` /
`report` / `done` / `error`。

### 各事件 `data` 字段

| type | data 字段 |
|------|-----------|
| `plan` | `steps`（规划步骤列表） |
| `step_start` | `step_id`、`goal` |
| `tool_call` | `step_id`、`tool`、`args` |
| `tool_result` | `step_id`、`ok`、`content`、`sources` |
| `decision` | `action`、`reason` |
| `report` | `report`（结构化报告）、`markdown`（渲染后的正文） |
| `done` | `stop_reason`、`steps`、`tokens`、`cost_cny`、`memory_writes` |
| `error` | `message`、`retriable` |

### 回放

```bash
curl http://127.0.0.1:8000/v1/agent/runs/<run_id>
```

## 长期记忆（Memory）— Day44

`GET /v1/memories`：列出当前 workspace（本周固定 `default`）的全部长期记忆。

```bash
curl -s http://127.0.0.1:8000/v1/memories | python -m json.tool
# [{"id":"<uuid>","text":"报告先给结论","type":"preference","importance":0.9,"source_run":"...","created_at":"..."}]
```

`DELETE /v1/memories/{memory_id}`：删除单条记忆（`memory_id` 必须是 UUID，否则 422），
成功后返回 204。

```bash
curl -s -X DELETE -o /dev/null -w '%{http_code}\n' http://127.0.0.1:8000/v1/memories/<uuid>
# 204
```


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
| `done` | `stop_reason`、`steps`、`tokens`、`cost_cny` |
| `error` | `message`、`retriable` |

### 回放

```bash
curl http://127.0.0.1:8000/v1/agent/runs/<run_id>
```


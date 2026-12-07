# Agent 可靠性分层（重试 / 降级 / checkpoint）

> Day41（W11 Task 2）：让 Agent 在真实故障下「要么优雅完成、要么明确失败、还能断点续跑」。

核心原则：**每类错误只在一层处理**（重试只有一个主人），避免 SDK / Gateway / 节点三层
叠加把 1 次故障放大成 3×3×3 次调用。

## 重试分层表

| 层                  | 处理的错误                          | 策略                                                                 | 次数             |
| ------------------- | ----------------------------------- | -------------------------------------------------------------------- | ---------------- |
| OpenAI SDK          | —                                   | 关闭（`max_retries=0`）                                              | 0                |
| Gateway 单 provider | 超时、连接错误、429、5xx            | 指数退避重试（phase_01 已有，tenacity）                              | 2（`llm_max_attempts=3` 含首调） |
| Gateway 多 provider | 上一层重试耗尽                      | 切换到 fallback provider（`LLM_FALLBACK_*`）                          | 1 次切换         |
| 节点 RetryPolicy    | 结构化输出校验失败、偶发非 LLM 异常 | 重新执行整个节点（`LLM_RETRY`）                                       | `max_attempts=2` |
| 工具                | 超时、HTTP 错误、参数错误           | 不重试，`ToolResult(ok=False)` → 观察 → decider 决定换工具或 replan  | 0                |
| 全部失败            | `LLMUnavailable`                    | 不再重试，run 置 failed，发 error 事件                               | —                |

## 关键设计点

- **降级 ≠ 重试**：重试是同一 provider 再试；降级是换 provider。只对「对方的问题」
  （超时 / 429 / 5xx）降级，对「我们的问题」（400 / 401 参数或鉴权错误）不降级——
  换了 provider 也会错，应立即暴露。
- **`LLMUnavailable` 快速失败**：它代表所有 provider 都已重试并失败，`is_transient()`
  对它返回 `False`，节点 RetryPolicy 不再重试，避免拖长失败时间。
- **工具错误转观察**：`tools_node` 把失败写成 `Observation(ok=False)` 并聚合进 `errors`，
  由 decider（`prompts/decider.v1.1.md`）决定「换工具 / 换参数 / replan」，不在工具层重试。
- **checkpoint 断点续跑**：`AsyncSqliteSaver`（`thread_id = run_id`）在每个超步结束保存
  state；同一 `thread_id` 以 `None` 为输入再次调用即从 `next` 节点继续，已完成节点不重跑。
  未完成节点会整节点重新执行，因此节点要尽量幂等（有副作用的写操作放在审批后的独立节点）。

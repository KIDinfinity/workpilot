# ADR-0006：Agent 运行时采用 LangGraph（保留手写 v0 作为对照）

- 状态：已接受 · 日期：2026-12-09 · 关联：M7.2、M7.3、M7.4

## 背景

W10 手写 v0 能完成调研任务，但：

- 状态只在内存（`AgentState` 是普通对象，进程重启即丢）；
- 无法中断等待人工审批（调研→写操作之间需要 HITL，v0 的 if/else 循环里没有挂起点）；
- 无法断点续跑（一次 run 一旦结束，中间状态全部丢弃）；
- 流程只存在于 if/else 中，难以向他人解释（没有显式图 / 可视化）。

W12 需要会话记忆与写操作审批，v0 的手写循环每加一个能力都要改动控制流本身，
维护成本随能力线性上升。需要一次「运行时升级」并把理由记下来。

## 决策

采用 LangGraph StateGraph 作为 Agent 运行时：

- 节点内部继续调用自研 M1 Gateway（**不引入 LangChain 模型类**，LLM 入口保持单一）；
- checkpointer 使用 `langgraph-checkpoint-sqlite`（断点续跑，单机零运维）；
- HITL 使用 `interrupt()` + `Command(resume)`；
- 业务函数（`steps.py`）与工具（`tool_registry.py`）两版共享，框架可替换；
- 通过 `AGENT_VERSION` 特性开关切换 v0/v1，默认 v1、可一键回退 v0。

## 备选方案

1. **继续手写**：自己实现持久化、中断、可视化 —— 工作量大且易错，等于重造 LangGraph 的子集。
2. **LangChain AgentExecutor / 预置 ReAct agent**：黑盒循环，难以插入审批与自定义停止条件。
3. **其他 Agent 框架（多 Agent 协作类，如 CrewAI / AutoGen）**：超出范围（DA01 明确不做 Multi-Agent）。

## 后果

- **收益**：显式状态与 reducer；checkpoint / 恢复；`interrupt` 原生支持审批；`draw_mermaid` 可视化；JD 高频（LangGraph 是 Agent 工程岗位高频关键词）。
- **代价**：新增依赖与版本变动风险（API 参数名变化）；state 需可序列化（全部存 dict）；调试多了一层抽象；`recursion_limit` 等框架概念。
- **数据**：见 `eval/reports/20261209-agent-v0-vs-v1.md`（10 任务 × 2 版本对比：成功率 6/10 vs 7/10，平均成本 ¥0.0145 vs ¥0.0096，平均步数 4.4 vs 3.1，失败类型分布见报告）。

## 回退方案

`AGENT_VERSION=v0` 立即回退；`steps.py` 为两版共享，框架可替换。

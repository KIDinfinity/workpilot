# draft — 手写 loop_v0 的理由（Day37 Step1）

Agent 循环先手写 `plan → act → observe`（约 200 行，`app/agent/loop_v0.py`），不引入任何
Agent 框架，理由与 ADR 0004（手写 RAG）一脉相承：每个停止条件与每步 token/耗时都要能被
单独度量，为 W11 引入 LangGraph 提供可对照的基线。

- 4 个停止条件（finish / max_steps / token_budget / repeated_calls）+ max_replans 直接写进
  控制流，面试时能逐行讲清 Agent 何时停、为何停。
- 节点函数（plan_step / choose_action / decide_step / final_answer）是纯 async 函数，可单测、
  可单独换 LLM / prompt 版本。
- 依赖仅 `openai` SDK，镜像小、单机可跑，与现有 RAG / API 栈一致。

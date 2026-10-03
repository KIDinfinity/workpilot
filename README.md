# WorkPilot

> 一个可私有部署的「研发工作 AI 助手平台」：接入团队/个人研发知识，用带引用的 RAG 回答问题，
> 用可审批的 Agent 调用工具完成高频研发工作流，并通过 MCP 嵌入 IDE；自带评测、可观测、安全护栏和一键部署。

## 功能

- [ ] <功能 1>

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

## 评测

make eval → eval/reports/

## 部署

见 docs/runbook.md

## 路线图

| 版本      | 内容                                                  | 状态   |
| --------- | ----------------------------------------------------- | ------ |
| v0.0      | 仓库骨架 + 规范 + 模板                                | ✅     |
| v0.1      | LLM Gateway：结构化输出 / 流式 / 成本 / CLI           | W2–3   |
| v0.2–v0.4 | RAG MVP → 评测优化 → Web Console                      | W4–6   |
| v0.5      | P1：Knowledge 云端可访问                              | W7–8   |
| v0.6–v1.0 | Tools / Agent / Memory / HITL / MCP / Agent Eval → P2 | W9–16  |
| v1.1–v2.0 | 场景包 / 多空间 / 安全 / 回归 / 在线 Demo → P3        | W17–23 |

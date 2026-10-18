# Badcase 库

记录 DA-01 v0.1 问答能力的失败案例。每条 badcase 都要能被后续版本复测。

- 采集方式：`eval/runners/run_smoke.py` 冒烟 + 人工补充探针
- 采集日期：20261015
- 关联报告：`eval/reports/20261015-smoke-v0.1.md`
- 关联明细：`eval/runs/20261015-smoke-v0.1.jsonl`

| 字段 | 含义 |
|---|---|
| ID | `BC-序号`，全局唯一，不复用 |
| 版本 | 产生该 badcase 的问答版本（v0.1 = `prompts/qa_answer.v0.md`） |
| 问题 | 用户原始提问 |
| 现象 | 模型实际输出的问题点 |
| 期望 | 接入知识库后应该输出什么 |
| 根因分类 | 数据缺失（无检索） / 检索失败 / prompt 约束不足 / 幻觉 |
| 修复思路 | 计划在哪个里程碑解决 |
| 状态 | open / fixed / wontfix |

## 1. 案例列表

| ID | 版本 | 问题 | 现象 | 期望 | 根因分类 | 修复思路 | 状态 |
|---|---|---|---|---|---|---|---|
| BC-001 | v0.1 | WorkPilot 仓库的提交信息规范是什么？ | 拒答，并建议查看 `CONTRIBUTING.md`、`commitlint.config.js`、`.husky/commit-msg`——这四个文件在本仓库**都不存在**，属误导性建议 | 回答「Conventional Commits，类型含 feat/fix/docs/chore…」，并指向 `PROJECT_STANDARD.md` §3 | 数据缺失（无检索） | W4 把 `PROJECT_STANDARD.md` 切片入库，走 Grounded Answer 返回引用 | open |
| BC-002 | v0.1 | WorkPilot 的 `.env.example` 里价格相关配置键有哪些？ | 拒答，未列出任何键名 | 列出 `PRICE_CURRENCY`、`PRICE_INPUT_HIT_PER_M`、`PRICE_INPUT_MISS_PER_M`、`PRICE_OUTPUT_PER_M` | 数据缺失（无检索） | W4 语料加入 `.env.example` 与配置说明文档 | open |
| BC-003 | v0.1 | WorkPilot 项目里 React 组件文件和 hooks 分别怎么命名？ | 拒答，只给通用行业惯例（`UserProfile.tsx` / `useUserProfile.ts`），未命中仓库实际规范（组件 `PascalCase.tsx`、hooks `useXxx.ts`、其余 `camelCase.ts`） | 引用 `PROJECT_STANDARD.md` §2 的具体命名规则 | 数据缺失（无检索） | W4 同上；W5 检索命中后对比「通用惯例 vs 仓库规范」差异 | open |
| BC-004 | v0.1 | 在 WorkPilot 里新增环境变量要遵守哪些规则？ | 拒答，给出通用注意事项（命名前缀、不提交密钥等），未命中仓库 §4 的具体约束 | 引用 `PROJECT_STANDARD.md` §4 的规则条目 | 数据缺失（无检索） | W4 同上 | open |
| BC-005 | v0.1 | WorkPilot 支持哪些 LLM 供应商？ | 拒答，称未接入内部文档，建议查 provider 配置 | 回答当前接入 `deepseek`（可由 `LLM_PROVIDER` 切换），指向 `apps/api/app/llm/gateway.py` | 数据缺失（无检索） | W4 语料纳入 `apps/api` 关键配置与架构说明 | open |
| BC-006 | v0.1 | WorkPilot 的 API 有哪些端点？ | 拒答，并给出 Express/NestJS/FastAPI 的通用排查建议 | 列出 `/health`、`/v1/ask`、`/v1/ask/stream`、`/v1/chat`、`/v1/chat/stream`、`/v1/structured/answer`、`/v1/structured/breakdown` | 数据缺失（无检索） | W4 语料纳入 OpenAPI/路由清单；W6 考虑直接接入 `/openapi.json` | open |
| BC-007 | v0.1 | WorkPilot 的 v0.1 版本包含哪些能力？ | 拒答，建议查 CHANGELOG | 回答 v0.1 = 问答接口 + 冒烟评测 + badcase 库 | 数据缺失（无检索） | W4 语料纳入 `README.md` 的能力章节 | open |
| BC-008 | v0.1 | WorkPilot 用的开源许可证是什么？ | 拒答，建议查 `LICENSE` / `package.json` 的 license 字段——本仓库**既无 `LICENSE` 也无 `package.json` 的 license 字段** | 明确回答「内部项目，未声明开源许可证」 | 数据缺失（无检索） | W4 语料纳入仓库根目录事实；同时在 README 补充许可证说明 | open |
| BC-009 | v0.1 | 我们团队的 commit message 规范要求 scope 怎么写？（走 `/v1/ask/stream`） | 正文里把 `confidence: low` / `needs_more_context: true` 当成**自然语言文本**输出了——流式版不返回结构化信封，prompt 里的字段指令因此泄漏到正文 | 流式版应把置信度放进 `done` 事件，正文只保留人话 | prompt 约束不足 | W4 拆 prompt：结构化的约束只发给 `/v1/ask`，流式版用独立模板或直接在 prompt 里注明「不要输出字段名」 | open |

采集到的原始输出见 `eval/runs/20261015-smoke-v0.1.jsonl` 的 `full_answer` 字段（BC-001~004 对应 id `s04`/`s05`/`s08`/`s09`）；BC-009 的原始 SSE 流见本轮执行记录。

## 2. 本轮未观测到幻觉

- 冒烟 10 题 + 补充探针 8 题，共 **18 题**，其中私有/内部题 **8 题**：拒绝作答 8/8，高置信错误 0 条。
- v0 的三条硬约束（只答研发问题；未接入内部文档时必须声明无法确认并给 `confidence=low` + `needs_more_context=true`；不编造）在本轮**全部生效**。
- 因此 v0.1 的失效形态是**过度保守 / 无法作答**，而不是幻觉。这与 PLAN §10 的预期分支一致：把「拒答」记录为 badcase，同样证明「没有知识库就无法回答内部问题」。
- 唯一一条不属于「数据缺失」的 badcase 是 BC-009（流式版把 `confidence` 字段名写进正文），根因是 prompt 约束不足，不是幻觉。

## 3. 对 W4 的直接输入

1. 私有题可用率 **0/8 = 0%**，是所有失败里的第一大类，优先级最高。
2. 用户问「内部规范」时，模型倾向推荐 `CONTRIBUTING.md` / `LICENSE` / `CHANGELOG` 这类**通用文件名**；本仓库的事实来源是 `PROJECT_STANDARD.md` + `README.md` + `.env.example` + `docs/`。W4 切分语料时必须覆盖这些真实入口。
3. Badcase 复测方式：把本表「问题」列固化为数据集（如 `eval/datasets/private_v1.jsonl`），用同一 runner 跑，人工判定列逐条勾选。

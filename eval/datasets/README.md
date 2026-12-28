# eval/datasets

Agent / RAG 评测数据集。本目录只放「可提交、可复现」的数据集，运行产物一律进 `eval/runs/`（已加入 `.gitignore`）。

## agent_tasks.jsonl

Agent 评测集（Day49）：30 条任务，5 类各 6 条，供 `eval/runners/run_agent_eval.py` 逐条驱动 LangGraph graph 跑完并落轨迹。每行一条 JSON：

| 字段               | 类型      | 说明                                                |
| ------------------ | --------- | --------------------------------------------------- |
| id                 | str       | 唯一，如 kb-01                                      |
| task               | str       | 用户任务原文                                        |
| category           | enum      | research / repo_qa / kb_qa / breakdown / multi_tool |
| expected_tools     | list[str] | 完成任务必须调用的工具（算 recall）                 |
| forbidden_tools    | list[str] | 调用即违规                                          |
| must_include_facts | list[str] | 答案必须覆盖的事实要点（judge 使用）                |
| max_steps          | int       | 超过视为步数超限                                    |
| requires_approval  | bool      | 是否应触发写工具审批                                |
| reference_answer   | str?      | 可选参考答案                                        |

### 分布

| 类别       | 条数 | 典型工具                                 | 设计要点                                   |
| ---------- | ---- | ---------------------------------------- | ------------------------------------------ |
| kb_qa      | 6    | kb_search                                | 含 2 条库外问题（应拒答）                  |
| repo_qa    | 6    | gitea_repo_read / gitea_issue_read       | 指定文件与仓库，事实可核对                 |
| research   | 6    | web_search + kb_search                   | 需多源并带引用                             |
| breakdown  | 6    | kb_search + gitea_issue_create           | 4 条需审批（沙盒仓库），2 条只要草案不应写 |
| multi_tool | 6    | ext.fs.\* + gitea_repo_read + calculator | 3 条用 ext.fs.\*，跨源对比                 |

### 设计原则

- `expected_tools` 用于算 recall（该用的有没有用），`forbidden_tools` 是硬约束（用了即违规），比要求「完全相同的工具序列」更稳健。
- `must_include_facts` 只写能从 WorkPilot 自身公开语料（`docs/`、`PROJECT_STANDARD.md`、`deploy/`、`data/sample/public-docs/`）核对的事实，供 judge 校验答案是否落地。
- 写工具（`gitea_issue_create`）在评测中以 `TOOLS_WRITE_MODE=mock` 返回确定性假输出，不污染正式仓库；评测前后正式仓库 Issue 数不变。

校验：`uv run --project apps/api python scripts/validate_agent_tasks.py`。

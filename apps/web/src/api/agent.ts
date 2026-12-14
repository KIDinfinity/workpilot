// Agent 运行（v0.7）的前端契约，与后端 app/agent/schemas.py 的 AgentEvent 对齐。
// 每个 SSE 事件一条 `data:`，字段见 docs/api.md「Agent Run（SSE）」。
export type AgentEventType =
  | "plan"
  | "step_start"
  | "tool_call"
  | "tool_result"
  | "decision"
  | "report"
  | "approval_required"
  | "done"
  | "error";

export interface AgentUsage {
  tokens: number;
  cost_cny: number;
}

export interface AgentEvent {
  type: AgentEventType;
  run_id: string;
  seq: number;
  ts: string;
  data: Record<string, any>;
  usage?: AgentUsage | null;
}

// 来源表的一行（报告事件 data.report.sources），kind 决定 ref 如何解释：
//   web   -> ref 是 URL，可点击
//   gitea -> ref 是 "repo:path"
//   kb    -> ref 是 chunk_id（不可点击，仅文本）
export interface ReportSource {
  id: string;
  kind: "kb" | "web" | "gitea";
  ref: string;
  title: string;
}

// 最终报告（报告事件 data.report）。
export interface ResearchReport {
  title: string;
  summary: string;
  findings: { claim: string; sources: string[] }[];
  conflicts: string[];
  open_questions: string[];
  sources: ReportSource[];
}

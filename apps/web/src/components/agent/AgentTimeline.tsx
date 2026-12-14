import { useMemo } from "react";
import type { AgentEvent, AgentUsage } from "../../api/agent";
import { TimelineItem } from "./TimelineItem";

// 把事件流归并成「时间线条目」：一步 = tool_call + tool_result 合并为一项，
// 让用户直接看到「调用 → 结果 → 耗时」，减少视觉噪音。
export type TimelineEntry =
  | {
      kind: "plan";
      seq: number;
      steps: { id: number; goal: string; suggested_tool?: string | null }[];
      replan?: number;
      usage?: AgentUsage | null;
    }
  | {
      kind: "step";
      stepId: number;
      goal: string;
      tool?: string;
      args?: string;
      ok?: boolean;
      preview?: string;
      error?: string;
      latencyMs?: number;
      usage?: AgentUsage | null;
    }
  | {
      kind: "decision";
      seq: number;
      action: string;
      reason: string;
      usage?: AgentUsage | null;
    }
  | {
      kind: "approval";
      seq: number;
      tool: string;
      goal: string;
      args?: string;
    }
  | { kind: "error"; seq: number; message: string };

export function toEntries(events: AgentEvent[]): TimelineEntry[] {
  const out: TimelineEntry[] = [];
  let cur: Extract<TimelineEntry, { kind: "step" }> | null = null;
  for (const e of events) {
    switch (e.type) {
      case "plan":
        out.push({
          kind: "plan",
          seq: e.seq,
          steps: e.data.steps ?? [],
          replan: e.data.replan,
          usage: e.usage,
        });
        break;
      case "step_start":
        cur = { kind: "step", stepId: e.data.step_id, goal: e.data.goal };
        out.push(cur);
        break;
      case "tool_call":
        if (cur)
          Object.assign(cur, {
            tool: e.data.tool,
            args: e.data.args,
            usage: e.usage,
          });
        break;
      case "tool_result":
        if (cur)
          Object.assign(cur, {
            ok: e.data.ok,
            preview: e.data.preview,
            error: e.data.error,
            latencyMs: e.data.latency_ms,
          });
        break;
      case "decision":
        out.push({
          kind: "decision",
          seq: e.seq,
          action: e.data.action,
          reason: e.data.reason,
          usage: e.usage,
        });
        break;
      case "approval_required":
        out.push({
          kind: "approval",
          seq: e.seq,
          tool: e.data.tool,
          goal: e.data.goal ?? "",
          args: typeof e.data.args === "string" ? e.data.args : JSON.stringify(e.data.args),
        });
        break;
      case "error":
        out.push({ kind: "error", seq: e.seq, message: e.data.message });
        break;
    }
  }
  return out;
}

export function AgentTimeline({ events }: { events: AgentEvent[] }) {
  const entries = useMemo(() => toEntries(events), [events]);
  if (entries.length === 0) {
    return (
      <p className="p-4 text-sm text-gray-400">
        运行任务后，这里会按时间顺序展示规划 / 工具调用 / 决策。
      </p>
    );
  }
  return (
    <ol className="space-y-0" data-testid="agent-timeline">
      {entries.map((entry, i) => (
        <TimelineItem key={i} entry={entry} isLast={i === entries.length - 1} />
      ))}
    </ol>
  );
}

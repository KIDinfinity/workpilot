import { useCallback, useRef, useState } from "react";
import { readSSE } from "../lib/sse";
import type { AgentEvent } from "../api/agent";

type Status = "idle" | "running" | "waiting_approval" | "done" | "error";

export type Decision = "approve" | "reject" | "edit";

// approval_required 事件的 data：工具名 + 可编辑参数 + 目标步骤。
export interface PendingApproval {
  kind: string;
  tool: string;
  step_id: number;
  goal: string;
  args: Record<string, unknown>;
}

export function useAgentRun() {
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [status, setStatus] = useState<Status>("idle");
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingApproval | null>(null);
  const [busy, setBusy] = useState(false);
  const abortRef = useRef<AbortController | null>(null);
  const runIdRef = useRef<string | null>(null);

  // 统一处理一条事件：追加时间线 + 更新状态 / 审批挂起。
  const applyEvent = useCallback((ev: AgentEvent) => {
    setEvents((prev) => [...prev, ev]);
    if (ev.run_id) runIdRef.current = ev.run_id;
    if (ev.type === "done") {
      setStatus("done");
      setPending(null);
      setBusy(false);
    } else if (ev.type === "error") {
      setStatus("error");
      setError(String(ev.data.message ?? "agent run failed"));
      setPending(null);
      setBusy(false);
    } else if (ev.type === "approval_required") {
      setStatus("waiting_approval");
      setPending(ev.data as PendingApproval);
      setBusy(false);
    }
  }, []);

  const start = useCallback(
    async (task: string) => {
      abortRef.current?.abort(); // 新任务取消上一个未完成请求
      const ac = new AbortController();
      abortRef.current = ac;
      runIdRef.current = null;
      setEvents([]);
      setError(null);
      setPending(null);
      setBusy(false);
      setStatus("running");
      try {
        const res = await fetch("/v1/agent/run", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ task }),
          signal: ac.signal,
        });
        if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);
        for await (const { data } of readSSE(res.body)) {
          applyEvent(JSON.parse(data) as AgentEvent);
        }
      } catch (e) {
        // 用户点「停止」触发的中止不算错误
        if (!ac.signal.aborted) {
          setStatus("error");
          setError(e instanceof Error ? e.message : String(e));
        }
      }
    },
    [applyEvent],
  );

  // 审批决定（批准 / 拒绝 / 改参后批准）：以 SSE 续跑并把后续事件追加到同一时间线。
  const decide = useCallback(
    async (decision: Decision, edited?: Record<string, unknown>) => {
      const runId = runIdRef.current;
      if (!runId) return;
      setBusy(true);
      setStatus("running");
      try {
        const res = await fetch(`/v1/agent/runs/${runId}/approve`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(
            decision === "edit" ? { decision, edited_args: edited } : { decision },
          ),
        });
        if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);
        for await (const { data } of readSSE(res.body)) {
          applyEvent(JSON.parse(data) as AgentEvent);
        }
      } catch (e) {
        setStatus("error");
        setError(e instanceof Error ? e.message : String(e));
        setBusy(false);
      }
    },
    [applyEvent],
  );

  const stop = useCallback(() => {
    abortRef.current?.abort();
    setStatus("idle");
  }, []);

  const totals = events.reduce(
    (a, e) => ({
      tokens: a.tokens + (e.usage?.tokens ?? 0),
      cost: a.cost + (e.usage?.cost_cny ?? 0),
    }),
    { tokens: 0, cost: 0 },
  );

  return { events, status, error, pending, busy, start, stop, decide, totals };
}

import { useCallback, useRef, useState } from "react";
import { readSSE } from "../lib/sse";
import type { AgentEvent } from "../api/agent";

type Status = "idle" | "running" | "done" | "error";

export function useAgentRun() {
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [status, setStatus] = useState<Status>("idle");
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const start = useCallback(async (task: string) => {
    abortRef.current?.abort(); // 新任务取消上一个未完成请求
    const ac = new AbortController();
    abortRef.current = ac;
    setEvents([]);
    setError(null);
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
        const ev = JSON.parse(data) as AgentEvent;
        setEvents((prev) => [...prev, ev]);
        if (ev.type === "done") setStatus("done");
        if (ev.type === "error") {
          setStatus("error");
          setError(String(ev.data.message ?? "agent run failed"));
        }
      }
    } catch (e) {
      // 用户点「停止」触发的中止不算错误
      if (!ac.signal.aborted) {
        setStatus("error");
        setError(e instanceof Error ? e.message : String(e));
      }
    }
  }, []);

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

  return { events, status, error, start, stop, totals };
}

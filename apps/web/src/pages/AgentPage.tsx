import { useState, type FormEvent } from "react";
import { useAgentRun } from "../hooks/useAgentRun";
import { AgentTimeline } from "../components/agent/AgentTimeline";
import { ReportView } from "../components/agent/ReportView";
import { ApprovalCard } from "../components/agent/ApprovalCard";

const STATUS_LABEL: Record<string, string> = {
  idle: "空闲",
  running: "运行中…",
  waiting_approval: "等待审批",
  done: "完成",
  error: "出错",
};

export default function AgentPage() {
  const { events, status, error, pending, busy, start, stop, decide, totals } =
    useAgentRun();
  const [task, setTask] = useState("");

  const running = status === "running";
  const waitingApproval = status === "waiting_approval";
  const done = events.find((e) => e.type === "done");
  const report = [...events].reverse().find((e) => e.type === "report");
  const steps = (done?.data.steps as number | undefined) ?? 0;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const t = task.trim();
    if (!t) return;
    start(t);
  };

  return (
    <div className="flex h-full flex-col">
      <form onSubmit={submit} className="flex flex-col gap-2 border-b border-gray-200 p-3">
        <textarea
          value={task}
          onChange={(e) => setTask(e.target.value)}
          placeholder="输入任务，例如：调查公司内部对远程办公的政策"
          rows={2}
          className="w-full resize-none rounded border border-gray-300 p-2 text-sm focus:border-blue-500 focus:outline-none"
        />
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <button
              type="submit"
              disabled={running || waitingApproval}
              className="rounded bg-blue-600 px-4 py-1.5 text-sm text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {running ? "运行中" : "运行"}
            </button>
            <button
              type="button"
              onClick={stop}
              disabled={!running}
              className="rounded border border-gray-300 px-4 py-1.5 text-sm text-gray-700 hover:bg-gray-100 disabled:opacity-50"
            >
              停止
            </button>
            <span className="text-xs text-gray-500">{STATUS_LABEL[status]}</span>
          </div>
          {/* 汇总：步数 / tokens / 成本 */}
          <div className="flex items-center gap-3 text-xs text-gray-600">
            <span>步数 {steps}</span>
            <span>{totals.tokens} tokens</span>
            <span>¥{totals.cost.toFixed(4)}</span>
          </div>
        </div>
        {error && <p className="text-xs text-red-600">{error}</p>}
      </form>

      <div className="min-h-0 flex-1 overflow-y-auto p-3">
        <AgentTimeline events={events} />
        {pending && (
          <div className="mt-2">
            <ApprovalCard
              tool={pending.tool}
              goal={pending.goal}
              args={pending.args}
              busy={busy}
              onDecide={decide}
            />
          </div>
        )}
        {report && (
          <div className="mt-2 border-t border-gray-100 pt-3">
            <ReportView event={report} />
          </div>
        )}
      </div>
    </div>
  );
}

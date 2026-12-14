import type { AgentUsage } from "../../api/agent";
import type { TimelineEntry } from "./AgentTimeline";

const BADGE: Record<TimelineEntry["kind"], string> = {
  plan: "PLAN",
  step: "TOOL",
  decision: "DECIDE",
  approval: "HITL",
  error: "ERR",
};

function Meta({ usage, latencyMs }: { usage?: AgentUsage | null; latencyMs?: number }) {
  const parts: string[] = [];
  if (typeof latencyMs === "number") parts.push(`${latencyMs} ms`);
  if (usage?.tokens) parts.push(`${usage.tokens} tok`);
  if (usage && usage.cost_cny > 0) parts.push(`¥${usage.cost_cny.toFixed(4)}`);
  if (parts.length === 0) return null;
  return <span className="text-[11px] text-gray-400">· {parts.join(" · ")}</span>;
}

// 状态色：进行中（灰）/ ok（绿）/ 失败（红）；replan 决策用黄。
function statusColor(e: TimelineEntry): string {
  if (e.kind === "decision" && e.action === "replan") return "text-amber-600";
  if (e.kind === "approval") return "text-amber-600";
  if (e.kind === "step") {
    if (e.ok === undefined) return "text-gray-500";
    return e.ok ? "text-green-600" : "text-red-600";
  }
  if (e.kind === "error") return "text-red-600";
  return "text-blue-600";
}

export function TimelineItem({
  entry,
  isLast,
}: {
  entry: TimelineEntry;
  isLast: boolean;
}) {
  return (
    <li className="flex gap-3">
      {/* 左侧：文字徽标 + 竖线 */}
      <div className="flex flex-col items-center">
        <span
          className={`mt-0.5 w-14 shrink-0 rounded px-1.5 py-0.5 text-center text-[10px] font-semibold tracking-wide ${
            entry.kind === "error"
              ? "bg-red-100 text-red-700"
              : entry.kind === "decision" || entry.kind === "approval"
                ? "bg-amber-100 text-amber-700"
                : entry.kind === "plan"
                  ? "bg-blue-100 text-blue-700"
                  : "bg-gray-200 text-gray-700"
          }`}
        >
          {BADGE[entry.kind]}
        </span>
        {!isLast && <div className="mt-1 w-px flex-1 bg-gray-200" />}
      </div>

      {/* 右侧：内容 */}
      <div className={`min-w-0 flex-1 pb-4 ${statusColor(entry)}`}>
        {entry.kind === "plan" && (
          <div>
            <div className="flex flex-wrap items-center gap-2 text-sm font-medium">
              {entry.replan ? `重新规划 #${entry.replan}` : "规划"}
              <Meta usage={entry.usage} />
            </div>
            <ol className="mt-1 list-inside list-decimal space-y-0.5 text-xs text-gray-600">
              {entry.steps.map((s) => (
                <li key={s.id}>
                  {s.goal}
                  {s.suggested_tool ? (
                    <span className="ml-1 text-gray-400">（{s.suggested_tool}）</span>
                  ) : null}
                </li>
              ))}
            </ol>
          </div>
        )}

        {entry.kind === "step" && (
          <div>
            <div className="flex flex-wrap items-center gap-2 text-sm font-medium">
              <span>
                Step {entry.stepId}
                {entry.tool ? ` · ${entry.tool}` : ""}
              </span>
              <Meta usage={entry.usage} latencyMs={entry.latencyMs} />
              {entry.ok === undefined && (
                <span className="text-xs text-gray-400">进行中…</span>
              )}
            </div>
            <p className="mt-0.5 text-xs text-gray-600">{entry.goal}</p>
            {entry.args && (
              <details className="mt-1 text-xs">
                <summary className="cursor-pointer text-gray-500 hover:text-gray-700">
                  参数
                </summary>
                <pre className="mt-1 whitespace-pre-wrap break-all rounded bg-gray-50 p-2 text-xs text-gray-700">
                  {entry.args}
                </pre>
              </details>
            )}
            {(entry.preview || entry.error) && (
              <details className="mt-1 text-xs" open={entry.ok === false}>
                <summary className="cursor-pointer text-gray-500 hover:text-gray-700">
                  结果
                </summary>
                {/* 工具结果是外部不可信原文，只能作为文本节点渲染，绝不 dangerouslySetInnerHTML */}
                <pre className="mt-1 whitespace-pre-wrap break-all rounded bg-gray-50 p-2 text-xs text-gray-700">
                  {entry.error ?? entry.preview}
                </pre>
              </details>
            )}
          </div>
        )}

        {entry.kind === "decision" && (
          <div>
            <div className="flex flex-wrap items-center gap-2 text-sm font-medium">
              {entry.action}
              <Meta usage={entry.usage} />
            </div>
            <p className="mt-0.5 text-xs text-gray-600">{entry.reason}</p>
          </div>
        )}

        {entry.kind === "approval" && (
          <div>
            <div className="text-sm font-medium">
              等待审批 · {entry.tool}
            </div>
            <p className="mt-0.5 text-xs text-gray-600">{entry.goal}</p>
            {entry.args && (
              <details className="mt-1 text-xs">
                <summary className="cursor-pointer text-gray-500 hover:text-gray-700">
                  参数
                </summary>
                <pre className="mt-1 whitespace-pre-wrap break-all rounded bg-amber-50 p-2 text-xs text-gray-700">
                  {entry.args}
                </pre>
              </details>
            )}
          </div>
        )}

        {entry.kind === "error" && (
          <div className="text-sm font-medium">{entry.message}</div>
        )}
      </div>
    </li>
  );
}

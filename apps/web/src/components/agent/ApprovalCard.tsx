import { useState } from "react";
import type { Decision } from "../../hooks/useAgentRun";

// 写工具人工审批卡片：展示可编辑参数，支持批准 / 拒绝 / 改参后批准。
// 参数是外部不可信数据，只作为纯文本渲染，绝不 dangerouslySetInnerHTML。
export function ApprovalCard({
  tool,
  goal,
  args,
  busy,
  onDecide,
}: {
  tool: string;
  goal?: string;
  args: Record<string, unknown>;
  busy: boolean;
  onDecide: (d: Decision, edited?: Record<string, unknown>) => void;
}) {
  const original = JSON.stringify(args, null, 2);
  const [text, setText] = useState(original);
  const [err, setErr] = useState<string | null>(null);

  const approve = () => {
    if (text === original) return onDecide("approve");
    try {
      onDecide("edit", JSON.parse(text));
    } catch {
      setErr("参数不是合法 JSON");
    }
  };

  return (
    <div className="rounded border border-amber-400 bg-amber-50 p-3">
      <div className="font-medium">
        需要审批：{tool}（写操作）
      </div>
      {goal ? <p className="mt-0.5 text-xs text-gray-600">{goal}</p> : null}
      <textarea
        className="mt-2 w-full resize-y rounded border border-amber-300 bg-white p-2 font-mono text-xs"
        rows={8}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setErr(null);
        }}
      />
      {err && <div className="text-xs text-red-600">{err}</div>}
      <div className="mt-2 flex gap-2">
        <button
          disabled={busy}
          onClick={approve}
          className="rounded bg-blue-600 px-4 py-1.5 text-sm text-white hover:bg-blue-700 disabled:opacity-50"
        >
          批准{text !== original ? "（已修改）" : ""}
        </button>
        <button
          disabled={busy}
          onClick={() => onDecide("reject")}
          className="rounded border border-gray-300 px-4 py-1.5 text-sm text-gray-700 hover:bg-gray-100 disabled:opacity-50"
        >
          拒绝
        </button>
      </div>
    </div>
  );
}

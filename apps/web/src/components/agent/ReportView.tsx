import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import rehypeSanitize from "rehype-sanitize";
import type { AgentEvent, ReportSource } from "../../api/agent";

// 判断 ref 是否可直接作为链接打开（web 来源是 URL；gitea/kb 的 ref 不是 URL）。
function isUrl(ref: string): boolean {
  return /^https?:\/\//.test(ref);
}

function SourceRow({ source }: { source: ReportSource }) {
  return (
    <li className="flex items-start gap-2 text-xs">
      <span className="mt-0.5 shrink-0 rounded bg-gray-100 px-1 text-[10px] font-medium text-gray-600">
        {source.kind}
      </span>
      <span className="min-w-0 break-all">
        <span className="font-medium text-gray-700">[{source.id}]</span>{" "}
        {source.title || source.ref}
        {isUrl(source.ref) ? (
          <a
            href={source.ref}
            target="_blank"
            rel="noopener noreferrer"
            className="ml-1 text-blue-600 underline hover:text-blue-800"
          >
            {source.ref}
          </a>
        ) : (
          <span className="ml-1 text-gray-400">{source.ref}</span>
        )}
      </span>
    </li>
  );
}

// 渲染最终报告：Markdown 正文经 rehype-sanitize 清洗；来源单独列出，URL 可点击。
export function ReportView({ event }: { event?: AgentEvent }) {
  if (!event) return null;
  const markdown = String(event.data.markdown ?? "");
  const sources = (event.data.report?.sources ?? []) as ReportSource[];

  return (
    <section data-testid="agent-report" className="space-y-3">
      <div className="prose prose-sm max-w-none break-words">
        <ReactMarkdown
          remarkPlugins={[remarkGfm]}
          rehypePlugins={[rehypeSanitize]}
          components={{
            a: ({ href, children }) => (
              <a href={href} target="_blank" rel="noopener noreferrer">
                {children}
              </a>
            ),
          }}
        >
          {markdown}
        </ReactMarkdown>
      </div>

      {sources.length > 0 && (
        <div className="rounded border border-gray-200 bg-gray-50 p-3">
          <h3 className="mb-2 text-sm font-medium text-gray-700">
            来源（{sources.length}）
          </h3>
          <ul className="space-y-1">
            {sources.map((s) => (
              <SourceRow key={s.id} source={s} />
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

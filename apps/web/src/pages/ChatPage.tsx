import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";

type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  error?: boolean;
};

export default function ChatPage() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const listRef = useRef<HTMLUListElement>(null);

  const push = (m: Omit<ChatMessage, "id">) =>
    setMessages((prev) => [...prev, { id: crypto.randomUUID(), ...m }]);

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight });
  }, [messages, loading]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const question = input.trim();
    if (!question || loading) return;
    setInput("");
    push({ role: "user", content: question });
    setLoading(true);
    try {
      const res = await api.ask({ question });
      push({ role: "assistant", content: res.answer });
    } catch (err) {
      const msg =
        err instanceof ApiError
          ? `请求失败（${err.status}）：${err.message}`
          : "网络错误，请确认 API 已启动";
      push({ role: "assistant", content: msg, error: true });
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mx-auto flex h-full max-w-3xl flex-col p-4">
      <ul ref={listRef} className="flex-1 overflow-y-auto">
        {messages.length === 0 && (
          <li className="mt-8 text-center text-gray-400">
            输入问题，向知识库提问（答案带引用）。
          </li>
        )}
        {messages.map((m) => (
          <li key={m.id} className="mb-2 flex">
            <div
              className={`max-w-[80%] whitespace-pre-wrap rounded px-3 py-2 ${
                m.error
                  ? "bg-red-100 text-red-700"
                  : m.role === "user"
                    ? "ml-auto bg-blue-600 text-white"
                    : "bg-gray-100 text-gray-800"
              }`}
            >
              {m.content}
            </div>
          </li>
        ))}
        {loading && <li className="text-gray-400">思考中…</li>}
      </ul>
      <form onSubmit={onSubmit} className="mt-2 flex gap-2">
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              e.currentTarget.form?.requestSubmit();
            }
          }}
          placeholder="输入问题"
          rows={2}
          className="flex-1 resize-none rounded border border-gray-300 p-2"
        />
        <button
          type="submit"
          disabled={loading}
          className="rounded bg-blue-600 px-4 text-white disabled:opacity-50"
        >
          发送
        </button>
      </form>
    </div>
  );
}

import type { components } from "../types/api";

// 名字以 `pnpm gen:api` 生成文件为准：FastAPI 用 Pydantic 模型类名作为 schema 名。
// 两个 AskReq（/v1/ask 与 /v1/kb/ask）同名，OpenAPI 用模块路径消歧义。
export type AskRequest = components["schemas"]["app__routes__kb__AskReq"];
export type AskResponse = components["schemas"]["KBAnswer"];

export class ApiError extends Error {
  status: number;
  requestId?: string;
  constructor(status: number, message: string, requestId?: string) {
    super(message);
    this.status = status;
    this.requestId = requestId;
  }
}

export async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...init.headers },
  });
  if (!res.ok) {
    let message = res.statusText;
    try {
      const body = await res.json();
      const raw = body?.error?.message ?? body?.detail ?? message;
      message = typeof raw === "string" ? raw : JSON.stringify(raw);
    } catch {
      /* 响应不是 JSON，保留 statusText；兼容 Day27 的 {error:{message}} 与 FastAPI 默认 {detail} */
    }
    throw new ApiError(
      res.status,
      message,
      res.headers.get("x-request-id") ?? undefined,
    );
  }
  return (await res.json()) as T;
}

export const api = {
  ask: (body: AskRequest) =>
    request<AskResponse>("/v1/kb/ask", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};

"""Gitea 只读工具：gitea_repo_read / gitea_issue_read。

安全要点：
- 仓库白名单（GITEA_READ_REPOS）：模型生成的 repo 参数不可信，token 能读 ≠ Agent 该读。
- 路径校验：拒绝 ``..`` 穿越。
- 只读 token（repository: Read + issue: Read），可撤销、限 scope。
"""

import base64
from typing import Literal

import httpx
from pydantic import BaseModel, Field

from app.core.config import settings
from app.tools.common import clip, wrap_untrusted
from app.tools.registry import SourceRef, ToolOutput, register

REPO_PATTERN = r"^[\w.-]+/[\w.-]+$"


def _client() -> httpx.AsyncClient:
    token = settings.gitea_token.get_secret_value() if settings.gitea_token else ""
    return httpx.AsyncClient(
        base_url=settings.gitea_base_url,
        timeout=10,
        headers={"Authorization": f"token {token}"},
    )


def _check_repo(repo: str) -> tuple[str, str]:
    if repo not in settings.gitea_read_repos:
        raise PermissionError(f"repo not allowed: {repo}")
    owner, name = repo.split("/")
    return owner, name


class RepoReadArgs(BaseModel):
    repo: str = Field(..., pattern=REPO_PATTERN, description="owner/repo")
    path: str = Field("", max_length=300, description="目录或文件路径，空字符串=仓库根目录")


@register(
    name="gitea_repo_read",
    args_model=RepoReadArgs,
    timeout_s=10,
    description="读取 Gitea 代码仓库：path 为目录时列出文件，为文件时返回文件内容。"
    "用于查看 README、配置、源码、docs 等仓库内文件。",
)
async def gitea_repo_read(args: RepoReadArgs) -> ToolOutput:
    owner, name = _check_repo(args.repo)
    path = args.path.strip("/")
    if ".." in path.split("/"):
        raise ValueError("invalid path")
    url = f"/api/v1/repos/{owner}/{name}/contents" + (f"/{path}" if path else "")
    async with _client() as c:
        r = await c.get(url)
        r.raise_for_status()
        data = r.json()
    if isinstance(data, list):
        body = "\n".join(f"[{i['type']}] {i['path']}" for i in data)
    else:
        body = base64.b64decode(data.get("content") or "").decode("utf-8", errors="replace")
    src = f"gitea:{args.repo}/{path}"
    return ToolOutput(
        text=wrap_untrusted(src, clip(body)),
        sources=[SourceRef(kind="gitea", ref=f"{args.repo}:{path or '/'}", title=path or args.repo)],
    )


class IssueCreateArgs(BaseModel):
    title: str = Field(..., min_length=4, max_length=120)
    body: str = Field("", max_length=4000, description="Markdown 正文：背景、任务、验收标准")


class IssueReadArgs(BaseModel):
    repo: str = Field(..., pattern=REPO_PATTERN)
    query: str | None = Field(None, max_length=100, description="关键词，可空")
    state: Literal["open", "closed", "all"] = "open"
    limit: int = Field(10, ge=1, le=20)


@register(
    name="gitea_issue_read",
    args_model=IssueReadArgs,
    timeout_s=10,
    description="列出或按关键词搜索 Gitea 仓库的 Issue（标题、状态、链接、正文摘要）。",
)
async def gitea_issue_read(args: IssueReadArgs) -> ToolOutput:
    owner, name = _check_repo(args.repo)
    params = {"state": args.state, "type": "issues", "limit": args.limit}
    if args.query:
        params["q"] = args.query
    async with _client() as c:
        r = await c.get(f"/api/v1/repos/{owner}/{name}/issues", params=params)
        r.raise_for_status()
        items = r.json()
    body = (
        "\n".join(
            f"#{i['number']} [{i['state']}] {i['title']} {i['html_url']}\n"
            f"  {(i.get('body') or '')[:200]}"
            for i in items
        )
        or "（无 Issue）"
    )
    return ToolOutput(
        text=wrap_untrusted(f"gitea:{args.repo}/issues", clip(body)),
        sources=[SourceRef(kind="gitea", ref=i["html_url"], title=i["title"]) for i in items],
    )


@register(
    name="gitea_issue_create",
    args_model=IssueCreateArgs,
    permission="write",
    timeout_s=15,
    description="在团队沙盒仓库创建一个 Issue（写操作，执行前需要人工审批）。"
    "只在用户明确要求创建任务/Issue 时使用。",
)
async def gitea_issue_create(args: IssueCreateArgs) -> ToolOutput:
    # 写工具策略（TOOLS_WRITE_MODE）：
    #   mock —— 返回确定性假输出、不发起 HTTP，供 eval 使用（不污染正式仓库）
    #   deny —— 直接拒绝写操作
    if settings.tools_write_mode == "mock":
        return ToolOutput(
            text=f"[mock] 未真实写入，已记录 Issue：{args.title}",
            sources=[SourceRef(kind="gitea", ref="mock://issue", title=args.title)],
        )
    if settings.tools_write_mode == "deny":
        raise PermissionError("WRITE_DISABLED: TOOLS_WRITE_MODE=deny")
    # 仓库固定为配置里的沙盒仓库，不接受模型传入 repo，模型无法把写操作指向别处
    owner, repo = settings.gitea_sandbox_repo.split("/")
    # 白名单纵深防御：配置了 WRITE_REPO_ALLOWLIST 时，沙盒仓库必须显式在内
    if settings.write_repo_allowlist and settings.gitea_sandbox_repo not in settings.write_repo_allowlist:
        raise PermissionError(f"WRITE_REPO_NOT_ALLOWED: {settings.gitea_sandbox_repo}")
    token = settings.gitea_write_token.get_secret_value()
    async with httpx.AsyncClient(
        base_url=settings.gitea_base_url,
        timeout=10,
        headers={"Authorization": f"token {token}"},
    ) as c:
        r = await c.post(
            f"/api/v1/repos/{owner}/{repo}/issues",
            json={"title": args.title, "body": args.body},
        )
        r.raise_for_status()
        data = r.json()
    return ToolOutput(
        text=f"已创建 #{data['number']} {data['html_url']}",
        sources=[SourceRef(kind="gitea", ref=data["html_url"], title=args.title)],
    )

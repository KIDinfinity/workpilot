"""POST /v1/tools/invoke 只读白名单测试（Day46）。

验证：
- 写工具 gitea_issue_create → 403（permission 不是 read）。
- read 工具但不在白名单（kb_search）→ 403（显式白名单）。
- 未知工具 → 404。
"""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_write_tool_forbidden():
    r = client.post("/v1/tools/invoke", json={"name": "gitea_issue_create", "args": {}})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "TOOL_FORBIDDEN"


def test_read_tool_not_in_whitelist_forbidden():
    # kb_search 是 read 工具，但不在 MCP_EXPOSED 白名单 → 403（纵深防御）
    r = client.post("/v1/tools/invoke", json={"name": "kb_search", "args": {"query": "分支"}})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "TOOL_FORBIDDEN"


def test_unknown_tool_not_found():
    r = client.post("/v1/tools/invoke", json={"name": "no_such_tool", "args": {}})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "TOOL_NOT_FOUND"

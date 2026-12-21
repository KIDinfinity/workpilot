"""MCP Client 白名单过滤测试（Day47）。

验证 select_tools 只保留只读白名单工具：
- read_text_file / list_directory → 保留
- write_file / edit_file / move_file / create_directory → 丢弃（写工具）
- unknown_tool → 丢弃（未知工具默认拒绝）
"""

from mcp.types import Tool

from app.tools.mcp_client import FS_READ_ONLY, select_tools


def _tool(name: str) -> Tool:
    return Tool(name=name, description="", inputSchema={"type": "object", "properties": {}})


def test_select_tools_keeps_only_read_whitelist():
    tools = [
        _tool("read_text_file"),
        _tool("write_file"),
        _tool("edit_file"),
        _tool("move_file"),
        _tool("create_directory"),
        _tool("list_directory"),
        _tool("unknown_tool"),
    ]
    kept = {t.name for t in select_tools(tools, FS_READ_ONLY)}
    assert kept == {"read_text_file", "list_directory"}


def test_fs_read_only_is_exact():
    # 白名单必须与官方 filesystem server 的只读工具集一致，写工具绝不能混入
    assert FS_READ_ONLY == {
        "read_text_file", "read_file", "read_multiple_files", "list_directory",
        "directory_tree", "search_files", "get_file_info", "list_allowed_directories",
    }

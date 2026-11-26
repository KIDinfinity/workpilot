"""工具公共函数：截断 + 不可信内容包裹（间接注入防护）。

所有来自外部世界的内容（KB / Web / Gitea）都视为「数据」而非「指令」，
统一用 ``<tool_output source=... untrusted="true">`` 包裹，W15 Guardrail 复用同一格式。
"""

import html


def clip(text: str, limit: int = 4000) -> str:
    """按字符数截断；截断先于 wrap_untrusted，避免把闭合标签截掉。"""
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n…[已截断，原长 {len(text)} 字符]"


def wrap_untrusted(source: str, body: str) -> str:
    """把不可信内容包进带 source / untrusted 标记的标签。

    先转义正文中的 ``</tool_output>``，防止内容提前「闭合」标签、把后续文本挤出边界。
    """
    safe = body.replace("</tool_output>", "&lt;/tool_output&gt;")
    return (
        f'<tool_output source="{html.escape(source, quote=True)}" untrusted="true">\n'
        f"{safe}\n"
        f"</tool_output>"
    )

"""写入记忆前的正则脱敏（W12 Day44）。

记忆会跨会话注入到后续运行的提示词里，一旦把密钥 / 联系方式写进去，等于把这些敏感信息
长期留在向量库并在每次运行时回显。写入前在这里兜底脱敏：密钥、账号口令、40 位 hex token
（Gitea token 形态，也会命中 git SHA，可接受）、手机号、邮箱一律替换为占位符。

只做「删敏感值」，不做「识别语义」；真正的隐私控制（用户可删除）在 API 层。
"""

import re

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\b(?:sk|ghp|gho|glpat|tvly)[-_][A-Za-z0-9_\-]{16,}"), "[REDACTED_KEY]"),
    (re.compile(r"(?i)\b(?:api[_-]?key|token|secret|password)\s*[:=]\s*\S+"), "[REDACTED_SECRET]"),
    (re.compile(r"\b[0-9a-f]{40}\b"), "[REDACTED_TOKEN]"),  # Gitea token 形态（也会命中 git SHA，可接受）
    (re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)"), "[REDACTED_PHONE]"),
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "[REDACTED_EMAIL]"),
]


def redact(text: str) -> str:
    for pat, repl in _PATTERNS:
        text = pat.sub(repl, text)
    return text

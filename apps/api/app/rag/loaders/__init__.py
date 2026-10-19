from pathlib import Path

from app.rag.loaders.html import load_html
from app.rag.loaders.markdown import load_markdown
from app.rag.loaders.pdf import load_pdf
from app.rag.models import Document

LOADERS = {".md": load_markdown, ".pdf": load_pdf, ".html": load_html, ".htm": load_html}


def load_dir(root: Path, workspace: str = "default") -> tuple[list[Document], int]:
    docs: list[Document] = []
    seen: set[str] = set()
    dup = 0
    for p in sorted(root.rglob("*")):
        fn = LOADERS.get(p.suffix.lower())
        if not fn or p.name == "SOURCES.md":
            continue
        doc = fn(p, root, workspace)
        if doc is None or not doc.text.strip():
            continue
        if doc.id in seen:
            dup += 1
            continue
        seen.add(doc.id)
        docs.append(doc)
    return docs, dup

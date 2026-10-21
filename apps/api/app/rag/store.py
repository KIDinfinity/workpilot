from qdrant_client import AsyncQdrantClient, models

from app.core.config import settings
from app.rag.chunking import Chunk
from app.rag.models import Document


class QdrantStore:
    def __init__(self, url: str = settings.qdrant_url) -> None:
        self.client = AsyncQdrantClient(url=url)

    async def ensure_collection(self, name: str, size: int = 1024) -> None:
        if await self.client.collection_exists(name):
            return
        await self.client.create_collection(
            name, vectors_config=models.VectorParams(size=size, distance=models.Distance.COSINE)
        )
        for key in ("doc_id", "source", "workspace"):
            await self.client.create_payload_index(
                name, field_name=key, field_schema=models.PayloadSchemaType.KEYWORD
            )

    async def upsert(
        self, name: str, doc: Document, chunks: list[Chunk], vectors: list[list[float]]
    ) -> None:
        points = [
            models.PointStruct(
                id=c.id,
                vector=v,
                payload={
                    "doc_id": c.doc_id,
                    "title": doc.title,
                    "source": doc.source,
                    "section": c.section,
                    "text": c.text,
                    "order": c.order,
                    "workspace": doc.metadata.workspace,
                },
            )
            for c, v in zip(chunks, vectors, strict=True)
        ]
        await self.client.upsert(name, points=points, wait=True)

    async def _delete(self, name: str, key: str, value: str) -> None:
        flt = models.Filter(
            must=[models.FieldCondition(key=key, match=models.MatchValue(value=value))]
        )
        await self.client.delete(name, points_selector=models.FilterSelector(filter=flt), wait=True)

    async def delete_by_doc(self, name: str, doc_id: str) -> None:
        await self._delete(name, "doc_id", doc_id)

    async def delete_by_source(self, name: str, source: str) -> None:
        await self._delete(name, "source", source)

    async def count(self, name: str) -> int:
        return (await self.client.count(name, exact=True)).count


store = QdrantStore()

from typing import Protocol

from app.models.quran import QuranDocument
from app.models.rag import RetrievalResult


class QuranRepository(Protocol):
    async def match_chunks(self, embedding: list[float], top_k: int) -> list[RetrievalResult]: ...

    async def match_chunks_hybrid(
        self, embedding: list[float], query_text: str, top_k: int
    ) -> list[RetrievalResult]: ...

    async def get_documents(self, ids: list[str]) -> list[QuranDocument]: ...

    async def get_verse_documents(self, verse_keys: list[str]) -> list[QuranDocument]: ...

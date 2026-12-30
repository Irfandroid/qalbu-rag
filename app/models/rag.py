from pydantic import BaseModel


class RetrievalResult(BaseModel):
    child_id: str
    parent_id: str
    score: float
    chunk_type: str
    surah_number: int
    surah_name: str
    ayah_start: int
    ayah_end: int
    # Raw per-arm scores from hybrid retrieval; None in vector-only mode.
    cosine_score: float | None = None
    lexical_score: float | None = None

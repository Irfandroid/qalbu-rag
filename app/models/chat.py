from typing import Literal

from pydantic import BaseModel, Field

MAX_MESSAGE_CHARS = 1500
MAX_HISTORY_MESSAGES = 6
MAX_HISTORY_CONTENT = MAX_MESSAGE_CHARS


class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=MAX_HISTORY_CONTENT)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=MAX_MESSAGE_CHARS)
    history: list[ChatHistoryItem] = Field(
        default_factory=list, max_length=MAX_HISTORY_MESSAGES
    )


class QuranReference(BaseModel):
    parent_id: str
    # Local models sometimes return only parent_id. CitationValidator fills the
    # canonical fields from an actually retrieved parent before a reference can
    # reach an API response.
    surah_number: int | None = None
    surah_name: str | None = None
    ayah_start: int | None = None
    ayah_end: int | None = None


class QuranEvidence(QuranReference):
    arabic_text: str | None = None
    translation: str | None = None
    translation_language: str | None = None
    translation_name: str | None = None
    tafsir: str | None = None
    source_status: str
    themes: list[str] = Field(default_factory=list)


class HadithEvidence(BaseModel):
    hadith_id: str
    title: str | None = None
    text: str
    arabic_text: str | None = None
    explanation: str | None = None
    arabic_explanation: str | None = None
    grade: str | None = None
    attribution: str | None = None
    source_url: str | None = None
    source_status: str = "Sumber: HadeethEnc.com"
    language: str = "id"


class QalbuDraft(BaseModel):
    answer: str
    references: list[QuranReference]
    safety_note: str | None = None


class QalbuResponse(QalbuDraft):
    evidence: list[QuranEvidence] = Field(default_factory=list)
    hadiths: list[HadithEvidence] = Field(default_factory=list)
    mode: Literal[
        "grounded_reflection",
        "sources_only",
        "scope_limit",
        "crisis",
        "no_source",
        "hadith",
    ] = "grounded_reflection"
    reason_code: str | None = None


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail

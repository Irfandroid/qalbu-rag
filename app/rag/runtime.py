"""Build the Qalbu RAG pipeline from settings and a repository.

Shared by the HTTP dependency and non-HTTP front ends (Telegram bot) so the
safety, retrieval, and validation stack stays identical everywhere.
"""

from app.core.config import Settings
from app.providers.factory import build_embedding_provider, build_llm_provider
from app.quran.repository import QuranRepository
from app.rag.citation_validator import CitationValidator
from app.rag.pipeline import QalbuRAG
from app.rag.retriever import QuranRetriever
from app.safety.guardrails import SafetyGuardrails


def build_rag_pipeline(settings: Settings, repository: QuranRepository) -> QalbuRAG:
    retriever = QuranRetriever(
        build_embedding_provider(settings),
        repository,
        settings.min_retrieval_score,
        settings.top_k_retrieval,
        settings.retrieval_parent_k,
        settings.retrieval_mode,
    )
    return QalbuRAG(
        SafetyGuardrails(),
        retriever,
        build_llm_provider(settings),
        CitationValidator(),
        profile=settings.qalbu_profile,
        crisis_line=settings.crisis_line,
        crisis_line_label=settings.crisis_line_label,
        max_context_tokens=settings.max_context_tokens,
        min_hadith_score=settings.min_hadith_score,
        generation_timeout_seconds=max(
            30.0, min(180.0, settings.request_timeout_seconds - 15)
        ),
    )

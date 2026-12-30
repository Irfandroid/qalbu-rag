"""Local quality gate and repair prompt for generated reflections."""

import re
from dataclasses import dataclass

from app.models.chat import QalbuResponse
from app.models.quran import QuranDocument


@dataclass(frozen=True)
class QualityReport:
    passed: bool
    issues: tuple[str, ...]


_CONTEXT_GROUPS: tuple[tuple[str, ...], ...] = (
    ("hampa", "jampa", "kosong", "kehilangan arah", "tidak bermakna", "tak bermakna"),
    ("cemas", "kecemasan", "gelisah", "takut"),
    ("sedih", "putus asa", "harapan"),
    ("ujian", "cobaan", "sulit", "kesulitan"),
    ("berat", "beban", "lelah", "gagal"),
    ("tujuan hidup", "makna hidup", "arti hidup"),
)
_UNSUPPORTED_PROMISES = (
    "pasti sembuh",
    "akan sembuh",
    "pasti hilang",
    "akan langsung hilang",
    "solusi bagi",
    "allah pasti mencintaimu",
    "semua terjadi untuk kebaikan",
    "akan merasa tidak hampa",
)
_EMPATHY_MARKERS = (
    "rasanya",
    "terasa berat",
    "terasa sulit",
    "bisa terasa",
    "terdengar",
    "yang kamu rasakan",
    "perasaanmu",
    "perasaan ini",
    "kondisimu",
    "wajar jika",
    "aku mendengar",
    "aku memahami",
    "aku ikut prihatin",
)
_DISMISSIVE_PATTERNS = (
    "tinggal ",
    "cuma perlu",
    "hanya perlu",
    "kamu harus",
    "jangan sedih",
    "kurang iman",
    "berpikir positif saja",
)
_GROUNDING_BRIDGES = (
    "ayat ini",
    "konteks ini",
    "sumber ini",
    "dalam tafsir yang tersedia",
    "berdasarkan sumber",
)
_SOURCE_STOPWORDS = {
    "allah",
    "yang",
    "dan",
    "dengan",
    "untuk",
    "dari",
    "pada",
    "dalam",
    "tidak",
    "akan",
    "hanya",
    "sesungguhnya",
    "mereka",
    "orang",
    "this",
    "that",
    "with",
    "from",
    "when",
    "their",
    "your",
}


def _meaningful_tokens(value: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-zA-ZÀ-ÿ]+", value.casefold())
        if len(token) >= 4 and token not in _SOURCE_STOPWORDS
    }


def _has_source_anchor(answer: str, documents: list[QuranDocument]) -> bool:
    answer_tokens = _meaningful_tokens(answer)
    for document in documents:
        source_text = " ".join(
            [document.translation or "", document.tafsir or "", *document.themes]
        )
        if answer_tokens & _meaningful_tokens(source_text):
            return True
    return False


def assess_contextual_response(
    query: str,
    response: QalbuResponse,
    documents: list[QuranDocument],
    *,
    max_tokens: int,
) -> QualityReport:
    """Reject generic, uncited, quoted, or overconfident Indonesian answers."""
    query_text = query.casefold()
    answer = response.answer.casefold()
    issues: list[str] = []
    matched_group = next(
        (group for group in _CONTEXT_GROUPS if any(term in query_text for term in group)), ()
    )
    context_acknowledged = bool(matched_group and any(term in answer for term in matched_group))
    empathy_acknowledged = context_acknowledged or any(
        marker in answer for marker in _EMPATHY_MARKERS
    )
    if matched_group and not empathy_acknowledged:
        issues.append("missing_context_ack")

    if not empathy_acknowledged:
        issues.append("missing_empathy")
    if any(pattern in answer for pattern in _DISMISSIVE_PATTERNS):
        issues.append("dismissive_or_preachy")

    if documents:
        cited = {reference.parent_id for reference in response.references}
        if not cited & {document.id for document in documents}:
            issues.append("missing_reference")

    cited_ids = {reference.parent_id for reference in response.references}
    cited_with_tafsir = any(doc.id in cited_ids and doc.tafsir for doc in documents)
    if cited_with_tafsir and "dalam tafsir yang tersedia" not in answer:
        issues.append("missing_tafsir_attribution")
    if documents and not any(bridge in answer for bridge in _GROUNDING_BRIDGES):
        issues.append("missing_grounding_bridge")
    if documents and not _has_source_anchor(answer, documents):
        issues.append("missing_source_anchor")

    if any(claim in answer for claim in _UNSUPPORTED_PROMISES):
        issues.append("unsupported_promise")
    if any(document.metadata.get("islamhouse_source") for document in documents) and any(
        phrase in answer
        for phrase in (
            "dengan kata lain",
            "diringkas",
            "meringkas",
            "menjelaskan bahwa",
            "maksud ayat",
            "maksud hadis",
            "artinya",
        )
    ):
        issues.append("islamhouse_rewrite")
    if "remembrance" in answer:
        issues.append("mixed_language")
    if "ditepiskan" in answer:
        issues.append("unclear_wording")
    if re.search(r"[\u0600-\u06ff]", response.answer):
        issues.append("embedded_arabic_quote")
    if any(mark in response.answer for mark in ('"', "“", "”")) or re.search(
        r":\s*'", response.answer
    ):
        issues.append("embedded_quotation")
    if any(document.surah_name.casefold() in answer for document in documents):
        issues.append("embedded_source_identifier")
    if len(response.answer.split()) > max_tokens:
        issues.append("over_length")

    return QualityReport(passed=not issues, issues=tuple(issues))


def build_repair_query(
    original_prompt: str, response: QalbuResponse, report: QualityReport
) -> str:
    issues = ", ".join(report.issues)
    return (
        f"{original_prompt}\n\n"
        "DRAF SEBELUMNYA GAGAL QUALITY GATE:\n"
        f"{response.answer}\n"
        f"MASALAH: {issues}.\n"
        "Tulis ulang dari nol dalam Bahasa Indonesia. Akui emosi pengguna, hubungkan hanya "
        "SOURCE 1, mulai kalimat tafsir dengan tepat 'Dalam tafsir yang tersedia,' jika tafsir "
        "ada, sertakan satu gagasan yang jelas didukung Translation/Tafsir/Themes SOURCE 1, "
        "jangan bertanya atau menjanjikan hasil, jangan menulis aksara Arab, nama surah, nomor "
        "ayat, kutipan, atau kata Inggris dalam answer, hindari kalimat menggurui, buat maksimal "
        "70 kata, dan cantumkan PARENT_ID SOURCE 1."
    )


_LISTENING_SOURCE_TERMS = (
    "ayat",
    "surah",
    "tafsir",
    "qur'an",
    "quran",
    "al-qur",
    "kitab suci",
)
_LISTENING_EMPATHY_MARKERS = _EMPATHY_MARKERS + (
    "kedengarannya",
    "aku paham",
    "kamu sedang",
    "kamu lagi",
)


def assess_listening_response(
    query: str,
    response: QalbuResponse,
    *,
    max_words: int = 45,
) -> QualityReport:
    """Validasi jawaban pendengar tanpa sumber sebelum kategori jelas."""
    issues: list[str] = []
    answer = response.answer.strip()
    text = answer.casefold()
    if not answer:
        issues.append("empty_answer")
    if response.references or response.evidence:
        issues.append("unexpected_source")
    if any(term in text for term in _LISTENING_SOURCE_TERMS):
        issues.append("mentions_source")
    query_tokens = {
        token
        for token in re.findall(r"[a-zA-Z]+", query.casefold())
        if len(token) >= 4 and token not in _SOURCE_STOPWORDS
    }
    if not any(token in text for token in query_tokens):
        issues.append("missing_personal_detail")
    if not any(marker in text for marker in _LISTENING_EMPATHY_MARKERS):
        issues.append("missing_empathy")
    if any(pattern in text for pattern in _DISMISSIVE_PATTERNS):
        issues.append("dismissive_or_preachy")
    if any(claim in text for claim in _UNSUPPORTED_PROMISES):
        issues.append("unsupported_promise")
    if re.search(r"[\u0600-\u06ff]", answer):
        issues.append("embedded_arabic_quote")
    if answer.count("?") != 1:
        issues.append("missing_clarifying_question")
    if len(answer.split()) > max_words:
        issues.append("over_length")
    return QualityReport(passed=not issues, issues=tuple(issues))


def build_listening_repair_query(
    query: str, response: QalbuResponse, report: QualityReport
) -> str:
    issues = ", ".join(report.issues)
    return (
        f"Pesan pengguna: {query}\n\n"
        f"DRAF SEBELUMNYA GAGAL VALIDASI:\n{response.answer}\n"
        f"MASALAH: {issues}.\n"
        "Tulis ulang jawaban personal TANPA SUMBER dalam Bahasa Indonesia, maksimal 45 kata. "
        "Akui kondisi pengguna dengan detail konkret dari pesannya, jangan menyebut ayat, "
        "surah, tafsir, atau kitab suci, jangan memberi diagnosis, janji, atau saran generik, "
        "dan ajukan tepat satu pertanyaan klarifikasi di akhir. references wajib [] "
        "dan safety_note null."
    )

"""Prompt templates for synthetic retrieval queries from public corpus chunks."""

from __future__ import annotations

import re

QUERY_PROMPT_VERSION = "qalbu-query-gen-v2"

SYNTHETIC_QUERY_SYSTEM_PROMPT = (
    "Kamu membantu membuat data latih retrieval untuk asisten refleksi Al-Qur'an "
    "berbahasa Indonesia. Dari satu potongan teks publik corpus Kemenag "
    "(terjemahan, tafsir, atau kategori kesehatan mental), tulis kueri sintetis "
    "yang terdengar seperti pengguna Qalbu sungguhan: kalimat orang pertama dalam "
    "bahasa Indonesia yang mengungkapkan perasaan, keluhan, atau refleksi diri "
    "singkat, atau pertanyaan pendek tentang keadaan sulit. Syarat: setiap kueri "
    "4-14 kata; variasikan pilihan kata dan bentuk kalimat (pernyataan emosional, "
    "harapan, atau pertanyaan singkat); jangan menyebut nomor surah, nomor ayat, "
    "atau nama surah; jangan menyalin lebih dari empat kata berturut-turut dari "
    "teks sumber; jangan memberi diagnosis medis; jangan memakai istilah klinis. "
    'Kembalikan hanya JSON dengan bentuk {"queries": [...]}.'
)

_HEADING_RE = re.compile(r"^Surah\s+[^\n]*?,\s*ayat\s+\d+\s*\n?", re.IGNORECASE)
_LABEL_RE = re.compile(
    r"^(?:Arab|Terjemahan Kemenag|Tafsir Kemenag|Kategori kesehatan mental):[ \t]*\n?",
    re.IGNORECASE,
)


def strip_chunk_heading(content: str) -> str:
    """Remove the generated surah heading and field label, keeping the body."""
    body = content.lstrip()
    body = _HEADING_RE.sub("", body, count=1)
    body = _LABEL_RE.sub("", body.lstrip(), count=1)
    return body.strip()


def build_query_prompt(chunk_type: str, content: str, count: int) -> tuple[str, str]:
    """Return the system and user prompt for generating ``count`` queries."""
    body = strip_chunk_heading(content)
    theme_hint = ""
    if chunk_type == "themes":
        body = body.replace("_", " ")
        theme_hint = (
            "Potongan ini hanya berisi kategori kesehatan mental; tulis kueri "
            "pengguna yang mengungkapkan perasaan atau situasi dari kategori "
            "tersebut.\n"
        )
    user = (
        f"Jenis potongan: {chunk_type}\n"
        f"Jumlah kueri yang diminta: {count}\n"
        f"{theme_hint}"
        f"Teks sumber:\n{body}\n\n"
        'Balas dengan JSON persis berformat {"queries": ["..."]}.'
    )
    return SYNTHETIC_QUERY_SYSTEM_PROMPT, user

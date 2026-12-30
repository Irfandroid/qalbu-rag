"""Shared constants for IslamHouse source adapters.

Terms summary (permission email from IslamHouse, 27 Des 2026):
- exact published text, no edits;
- attribution at display time;
- texts may be stored/indexed in the database, never committed as repo files;
- AI only quotes verbatim, never translates/summarizes/explains source text.
"""

QURANENC_BASE_URL = "https://quranenc.com/api/v1"
QURANENC_TRANSLATION_KEY = "indonesian_affairs"
QURANENC_SOURCE = "QuranEnc.com"
QURANENC_DEFAULT_CORPUS = "qalbu-quranenc-id-v1"
QURANENC_TEMPLATE_VERSION = "quranenc-template-v1"

HADEETHENC_BASE_URL = "https://hadeethenc.com/api/v1"
HADEETHENC_LANGUAGE = "id"
HADEETHENC_SOURCE = "HadeethEnc.com"

EMBEDDING_BATCH_SIZE = 32

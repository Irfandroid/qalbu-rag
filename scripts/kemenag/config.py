"""Shared paths, URLs, and batch sizes for the Kemenag corpus scripts."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

DEFAULT_MANIFEST = ROOT / "data/manifests/kemenag_reflection_verses.json"
DEFAULT_RAW_CACHE = ROOT / "data/raw/kemenag_reflection_scrape.json"
DEFAULT_BASE_URL = "https://quran-api.lpmqkemenag.id/alquran/data"

# Bump when the child chunk heading/body template changes so sync re-embeds.
EMBEDDING_TEMPLATE_VERSION = "qalbu-kemenag-template-v2"

CORPUS_PAGE_SIZE = 1000
EMBEDDING_BATCH_SIZE = 64
DOCUMENT_UPSERT_BATCH_SIZE = 64
CHUNK_UPSERT_BATCH_SIZE = 32
SYNC_BATCH_SIZE = 100

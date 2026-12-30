"""Build the full-Quran manifest and Indonesian snapshot from a complete cache.

    python -m scripts.kemenag.build_full_artifacts
"""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.quran.catalog import category_index, expand_ranges
from scripts.kemenag.cache import load_cache
from scripts.kemenag.config import ROOT
from scripts.kemenag.fetch_full import DEFAULT_OUTPUT, validate_cache
from scripts.kemenag.parsing import text
from scripts.kemenag.public_api import PublicQuranClient

FULL_MANIFEST = ROOT / "data/manifests/kemenag_full.json"
REFLECTION_MANIFEST = ROOT / "data/manifests/kemenag_reflection_verses.json"
EXTERNAL_DIR = ROOT / "data/external/indonesian-quran"
SNAPSHOT = EXTERNAL_DIR / "qalbu_quran_ayat_id.json"
SOURCE = EXTERNAL_DIR / "source.json"


def _write_atomic(path: Path, content: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(content)
    tmp.replace(path)


def _surah_metadata() -> list[dict[str, Any]]:
    client = PublicQuranClient(get_settings().request_timeout_seconds)
    try:
        return client.get_surah()
    finally:
        client.close()


def _snapshot_records(
    cache: dict[str, dict[str, Any]], names: dict[str, str]
) -> list[dict[str, Any]]:
    records = []
    for key in sorted(
        cache, key=lambda value: tuple(int(part) for part in value.split(":"))
    ):
        surah, ayah = (int(part) for part in key.split(":"))
        payload = cache[key]["surah_payload"]
        records.append(
            {
                "surah_number": surah,
                "surah_name": names[str(surah)],
                "ayah_number": ayah,
                "verse_key": key,
                "arabic": text(payload, "Text MSI Usmani", "Arabic", "arabic"),
                "translation_id": text(
                    payload, "Terjemahan", "Translation", "translation"
                ),
            }
        )
    return records


def build(
    cache_path: Path = DEFAULT_OUTPUT,
    manifest_path: Path = FULL_MANIFEST,
    snapshot_path: Path = SNAPSHOT,
    source_path: Path = SOURCE,
) -> None:
    cache = load_cache(cache_path)
    validate_cache(cache)
    surahs = _surah_metadata()
    if len(surahs) != 114:
        raise RuntimeError(f"Expected 114 surahs, got {len(surahs)}")
    names = {str(int(row["No Surah"])): str(row["Nama Surah"]) for row in surahs}
    ranges = [
        f"{int(row['No Surah'])}:1-{int(row['Jumlah Ayat'])}" for row in surahs
    ]
    for row in surahs:
        surah = int(row["No Surah"])
        count = int(row["Jumlah Ayat"])
        actual = max(
            int(key.split(":")[1]) for key in cache if int(key.split(":")[0]) == surah
        )
        if actual != count:
            raise RuntimeError(f"Surah {surah}: cache has {actual} ayat, portal {count}")

    by_verse, _ = category_index()
    reflection = json.loads(REFLECTION_MANIFEST.read_text(encoding="utf-8"))
    reflection_count = len(set(expand_ranges(reflection["ranges"])) & set(cache))
    tafsir_count = sum(
        1
        for row in cache.values()
        if text(row["tafsir_payload"], "Tafsir Ringkas", "Tafsir Tahlili")
    )
    manifest: dict[str, Any] = {
        "version": "qalbu-kemenag-v1",
        "corpus": "qalbu-kemenag-v1",
        "status": "verified_source",
        "verified_at": datetime.now(UTC).date().isoformat(),
        "source": {
            "provider": "Quran Kemenag API",
            "authority": "LPMQ Kementerian Agama RI",
            "api_url": "https://quran-api.lpmqkemenag.id/alquran/data",
            "public_api_url": "https://web-api.qurankemenag.net",
            "translation": "Terjemahan Kemenag 2019",
            "tafsir": ["Tafsir Kemenag Ringkas", "Tafsir Kemenag Tahlili"],
        },
        "counts": {
            "ranges": len(ranges),
            "unique_verses": len(cache),
            "parent_documents": len(cache),
            "reflection_subset": reflection_count,
            "child_counts": {
                "arabic": len(cache),
                "translation": len(cache),
                "tafsir": tafsir_count,
                "themes": sum(1 for key in cache if key in by_verse),
            },
        },
        "surah_names": names,
        "ranges": ranges,
    }
    _write_atomic(
        manifest_path,
        (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    )

    records = _snapshot_records(cache, names)
    snapshot_bytes = (
        json.dumps(records, ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")
    _write_atomic(snapshot_path, snapshot_bytes)
    source = {
        "dataset": snapshot_path.name,
        "record_count": len(records),
        "sha256": hashlib.sha256(snapshot_bytes).hexdigest(),
        "language": "id",
        "provided_by": "LPMQ Kementerian Agama RI (Quran Kemenag API)",
        "source_url": "https://quran-api.lpmqkemenag.id/alquran/data",
        "public_api_url": "https://web-api.qurankemenag.net",
        "fetched_at": datetime.now(UTC).date().isoformat(),
        "provenance_status": "official_portal",
        "usage_note": (
            "Full Quran snapshot (114 surah, 6.236 ayat) from official Kemenag APIs: "
            "authenticated portal getAyat/getAyatTafsir for 1:1-54:55, public "
            "quran.kemenag.go.id API for 55:1-114:6; translation is Kemenag 2019."
        ),
    }
    _write_atomic(
        source_path,
        (json.dumps(source, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
    )
    print(f"Manifest: {manifest_path} ({len(cache)} ayat, {len(names)} surah)")
    print(f"Snapshot: {snapshot_path} ({len(records)} records)")


if __name__ == "__main__":
    build()

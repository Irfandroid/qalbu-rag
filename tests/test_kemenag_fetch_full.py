import pytest

from scripts.kemenag.fetch_full import SURAH_AYAH_COUNTS, validate_cache


def _row(surah: int, ayah: int, arabic: str = "بِسْمِ", translation: str = "terjemahan"):
    return {
        "verse_key": f"{surah}:{ayah}",
        "surah_payload": {
            "Surah ID": str(surah),
            "No Ayat": str(ayah),
            "Text MSI Usmani": arabic,
            "Terjemahan": translation,
        },
        "tafsir_payload": {"Tafsir Ringkas": "tafsir"},
    }


def _complete_cache() -> dict:
    return {
        f"{surah}:{ayah}": _row(surah, ayah)
        for surah, count in enumerate(SURAH_AYAH_COUNTS, start=1)
        for ayah in range(1, count + 1)
    }


def test_validate_cache_accepts_complete_contiguous_cache():
    validate_cache(_complete_cache())


def test_validate_cache_rejects_missing_verses():
    cache = _complete_cache()
    cache.pop("114:6")
    with pytest.raises(RuntimeError, match="Expected 6236 verses"):
        validate_cache(cache)


def test_validate_cache_rejects_wrong_surah_distribution():
    cache = _complete_cache()
    cache.pop("114:2")
    cache["114:99"] = _row(114, 99)
    with pytest.raises(RuntimeError, match="Missing verse 114:2"):
        validate_cache(cache)


def test_validate_cache_rejects_cross_keyed_payload():
    cache = _complete_cache()
    cache["4:28"] = _row(4, 28)
    cache["4:28"]["surah_payload"]["Surah ID"] = "3"
    with pytest.raises(RuntimeError, match="mismatched surah number"):
        validate_cache(cache)


def test_validate_cache_rejects_missing_text():
    cache = _complete_cache()
    cache["1:1"] = _row(1, 1, arabic="")
    with pytest.raises(RuntimeError, match="missing Arabic text"):
        validate_cache(cache)

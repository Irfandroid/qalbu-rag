import hashlib
import json
from pathlib import Path

from app.quran.catalog import expand_ranges

ROOT = Path(__file__).resolve().parents[1]


def test_full_manifest_covers_all_surahs_and_verses():
    manifest = json.loads(
        (ROOT / "data/manifests/kemenag_full.json").read_text(encoding="utf-8")
    )
    keys = expand_ranges(manifest["ranges"])
    assert len(keys) == len(set(keys)) == 6236
    assert keys[0] == "1:1" and keys[-1] == "114:6"
    assert set(manifest["surah_names"]) == {str(i) for i in range(1, 115)}
    assert manifest["counts"]["unique_verses"] == 6236
    assert manifest["counts"]["child_counts"]["arabic"] == 6236

    active = json.loads(
        (ROOT / "data/manifests/kemenag_corpus_verses.json").read_text(encoding="utf-8")
    )
    assert set(expand_ranges(active["ranges"])) <= set(keys)


def test_external_snapshot_matches_full_manifest_and_source_hash():
    snapshot_path = ROOT / "data/external/indonesian-quran/qalbu_quran_ayat_id.json"
    records = json.loads(snapshot_path.read_text(encoding="utf-8"))
    source = json.loads(
        (ROOT / "data/external/indonesian-quran/source.json").read_text(encoding="utf-8")
    )
    manifest = json.loads(
        (ROOT / "data/manifests/kemenag_full.json").read_text(encoding="utf-8")
    )
    active = json.loads(
        (ROOT / "data/manifests/kemenag_corpus_verses.json").read_text(encoding="utf-8")
    )

    keys = [record["verse_key"] for record in records]
    manifest_keys = expand_ranges(manifest["ranges"])
    assert len(keys) == len(set(keys)) == 6236
    assert keys == sorted(keys, key=lambda value: tuple(map(int, value.split(":"))))
    assert set(keys) == set(manifest_keys)
    assert set(expand_ranges(active["ranges"])) <= set(keys)
    assert all(
        record["arabic"].strip() and record["translation_id"].strip()
        for record in records
    )
    assert source["record_count"] == 6236
    assert source["provenance_status"] == "official_portal"
    assert source["sha256"] == hashlib.sha256(snapshot_path.read_bytes()).hexdigest()
    assert {record["surah_name"] for record in records} == set(
        manifest["surah_names"].values()
    )

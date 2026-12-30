import httpx

from scripts.kemenag.public_api import HEADERS, PublicQuranClient


def test_public_quran_verse_normalizes_portal_fields():
    row = PublicQuranClient._verse(
        {
            "id": 4902,
            "surah_id": 55,
            "ayah": 1,
            "juz": 27,
            "page": 531,
            "arabic": " اَلرَّحْمٰنُۙ ",
            "latin": "Ar-raḥmān(u).",
            "translation": " (Allah) Yang Maha Pengasih,",
            "no_footnote": 1,
            "footnotes": None,
        }
    )
    assert row["Ayat ID"] == "4902"
    assert row["No Ayat"] == "1"
    assert row["Text MSI Usmani"] == "اَلرَّحْمٰنُۙ"
    assert row["Terjemahan"] == "(Allah) Yang Maha Pengasih,"
    assert row["Teks Foot"] == ""


def test_public_quran_client_requests_whole_surah_and_maps_tafsir():
    seen: list[tuple[str, dict[str, str]]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, dict(request.url.params)))
        if request.url.path == "/quran-ayah":
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "id": 4902,
                            "surah_id": 55,
                            "ayah": 1,
                            "arabic": "x",
                            "translation": "y",
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "data": {
                    "id": 4902,
                    "surah_id": 55,
                    "ayah": 1,
                    "tafsir": {"wajiz": "ringkas", "tahlili": "tahlili"},
                }
            },
        )

    client = PublicQuranClient(30)
    client.client.close()
    client.client = httpx.Client(
        base_url="https://web-api.qurankemenag.net",
        headers=HEADERS,
        transport=httpx.MockTransport(handler),
    )
    try:
        assert client.get_ayat(55)[0]["Ayat ID"] == "4902"
        tafsir = client.get_tafsir("4902")
    finally:
        client.close()
    assert seen == [
        ("/quran-ayah", {"start": "0", "limit": "300", "surah": "55"}),
        ("/quran-tafsir/4902", {}),
    ]
    assert tafsir["Tafsir Ringkas"] == "ringkas"
    assert tafsir["Tafsir Tahlili"] == "tahlili"

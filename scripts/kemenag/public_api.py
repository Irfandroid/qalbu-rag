"""Public official Kemenag Quran API (quran.kemenag.go.id) client.

Used as a fallback when the authenticated portal hits its daily quota.
"""

from typing import Any

import httpx

BASE_URL = "https://web-api.qurankemenag.net"
HEADERS = {
    "Origin": "https://quran.kemenag.go.id",
    "Referer": "https://quran.kemenag.go.id/",
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0",
}


class PublicQuranClient:
    def __init__(self, timeout: float) -> None:
        self.client = httpx.Client(
            base_url=BASE_URL, headers=HEADERS, timeout=timeout, follow_redirects=True
        )

    def close(self) -> None:
        self.client.close()

    def get_surah(self) -> list[dict[str, Any]]:
        response = self.client.get("/quran-surah")
        response.raise_for_status()
        return [
            {
                "No Surah": str(row["id"]),
                "Nama Surah": str(row.get("latin") or "").strip(),
                "Jumlah Ayat": str(row["num_ayah"]),
            }
            for row in response.json().get("data", [])
        ]

    def get_ayat(self, surah: int) -> list[dict[str, Any]]:
        response = self.client.get(
            "/quran-ayah", params={"start": 0, "limit": 300, "surah": surah}
        )
        response.raise_for_status()
        return [self._verse(row) for row in response.json().get("data", [])]

    def get_tafsir(self, ayat_id: str) -> dict[str, Any]:
        response = self.client.get(f"/quran-tafsir/{ayat_id}")
        response.raise_for_status()
        data = response.json()["data"]
        tafsir = data.get("tafsir") or {}
        return {
            "Ayat ID": str(data["id"]),
            "Surah ID": str(data["surah_id"]),
            "No Ayat": str(data["ayah"]),
            "Tafsir Ringkas": str(tafsir.get("wajiz") or "").strip(),
            "Tafsir Tahlili": str(tafsir.get("tahlili") or "").strip(),
        }

    @staticmethod
    def _verse(row: dict[str, Any]) -> dict[str, Any]:
        return {
            "Ayat ID": str(row["id"]),
            "Surah ID": str(row["surah_id"]),
            "No Ayat": str(row["ayah"]),
            "No Juz": str(row.get("juz") or ""),
            "Halaman": str(row.get("page") or ""),
            "Text MSI Usmani": str(row.get("arabic") or "").strip(),
            "Transliterasi": str(row.get("latin") or "").strip(),
            "Terjemahan": str(row.get("translation") or "").strip(),
            "No Foot": str(row.get("no_footnote") or ""),
            "Teks Foot": "" if row.get("footnotes") is None else str(row["footnotes"]),
            "Keterangan": "",
        }

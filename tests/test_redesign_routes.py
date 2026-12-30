from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app


def test_redesigned_pages_are_served() -> None:
    client = TestClient(app)
    pages = {
        "/chat": 'id="chat-form"',
        "/ayat": 'id="daily-verse"',
        "/riwayat": 'id="history-search"',
        "/pengaturan": 'id="theme-dark-btn"',
        "/masuk": "data-auth-signin",
    }
    for path, marker in pages.items():
        response = client.get(path)
        assert response.status_code == 200, path
        assert marker in response.text, path


def test_pages_keep_base_accessibility_and_copy_baseline() -> None:
    html_files = (
        "index.html",
        "chat.html",
        "ayat.html",
        "riwayat.html",
        "pengaturan.html",
        "masuk.html",
        "dataset.html",
        "dataset-detail.html",
    )
    for name in html_files:
        text = Path("frontend", name).read_text(encoding="utf-8")
        assert 'lang="id"' in text, name
        assert "class=\"skip-link\"" in text, name
        assert "<main" in text, name
        assert 'class="dot"' not in text, name
        assert "\u2014" not in text, name


def test_redline_copy_and_dataset_style_regressions_are_absent() -> None:
    index = Path("frontend/index.html").read_text(encoding="utf-8")
    masuk = Path("frontend/masuk.html").read_text(encoding="utf-8")
    chat = Path("frontend/chat.html").read_text(encoding="utf-8")
    dataset_css = Path("frontend/assets/css/dataset.css").read_text(encoding="utf-8")

    for text in (
        "hanya di perangkatmu",
        "Jeda Sejenak",
        "tafsir tepercaya",
        "Privat &amp; hanya",
    ):
        assert text not in index, text
    assert "terverifikasi" not in masuk
    assert "Selamat datang" not in masuk
    assert "Safety aktif" not in chat
    assert "Rujukan Kemenag RI" not in chat
    assert "Referensi Kemenag RI" not in chat
    assert "font-weight: 700" not in dataset_css


def test_disclaimer_copy_is_present_and_accurate() -> None:
    index = Path("frontend/index.html").read_text(encoding="utf-8")
    chat = Path("frontend/chat.html").read_text(encoding="utf-8")
    settings = Path("frontend/pengaturan.html").read_text(encoding="utf-8")
    masuk = Path("frontend/masuk.html").read_text(encoding="utf-8")
    riwayat = Path("frontend/riwayat.html").read_text(encoding="utf-8")

    assert 'id="home-disclaimer-title"' not in index
    assert "/pengaturan#batasan" in index
    assert "/pengaturan#bantuan" in index
    assert 'id="batasan"' in settings
    assert 'id="bantuan"' in settings
    assert "Butuh bantuan profesional gratis?" in settings
    assert "Bukan fatwa atau otoritas agama" in settings
    assert "Bukan layanan kesehatan mental atau krisis" in settings
    assert "Refleksi AI dapat keliru" in settings
    assert "Jangan masukkan data pribadi sensitif" in settings
    assert "/pengaturan#batasan" in chat
    assert "mode cloud" not in chat
    assert "pada free tier" not in chat
    assert "bukan diunggah" not in masuk
    assert "hanya tersimpan di browser" not in riwayat


def test_polish_copy_provenance_and_interaction_regressions() -> None:
    index = Path("frontend/index.html").read_text(encoding="utf-8")
    chat = Path("frontend/chat.html").read_text(encoding="utf-8")
    ayat = Path("frontend/ayat.html").read_text(encoding="utf-8")
    dataset = Path("frontend/dataset.html").read_text(encoding="utf-8")
    masuk = Path("frontend/masuk.html").read_text(encoding="utf-8")
    chat_js = Path("frontend/assets/js/chat.js").read_text(encoding="utf-8")
    disclaimer_js = Path("frontend/assets/js/disclaimer.js").read_text(
        encoding="utf-8"
    )
    verse_js = Path("frontend/assets/js/verse.js").read_text(encoding="utf-8")

    assert "Lajnah Pentashihan" not in ayat
    assert "Sumber: Quran Kemenag API" not in dataset
    assert "Kemenag RI" not in masuk
    assert "Request tambah" not in index
    assert 'class="footer-links body-sm"' in index
    assert "https://www.linkedin.com/in/muhirfanaf" in index
    assert "https://www.linkedin.com/in/muhirfanaf" in Path(
        "frontend/pengaturan.html"
    ).read_text(encoding="utf-8")
    assert "Salin Permintaan" in dataset
    assert "Request tambah" not in dataset
    assert 'id="results" aria-live=' not in dataset
    assert "session-source-pill" not in chat
    assert 'aria-hidden="true" inert' in chat
    assert 'id="char-count" aria-live=' not in chat
    assert "event.isComposing" in chat_js
    assert ".bubble.crisis" in chat_js
    assert "detail.inert = !open" in disclaimer_js
    assert "ayahRange" in verse_js

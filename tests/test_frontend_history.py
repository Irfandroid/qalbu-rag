from pathlib import Path


def test_chat_ui_keeps_local_history_controls() -> None:
    html = Path("frontend/index.html").read_text(encoding="utf-8")
    script = Path("frontend/assets/js/history.js").read_text(encoding="utf-8")
    assert 'id="home-form"' in html
    assert 'id="reflection-input"' in html
    assert 'id="history-list"' in html
    assert "qalbu.chat-history.v1" in script
    assert "localStorage" in script

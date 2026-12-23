import re
from pathlib import Path


def test_local_markdown_links_resolve():
    pages = [
        Path("README.md"),
        Path("data/README.md"),
        *sorted(Path("docs").glob("*.md")),
    ]
    missing: list[str] = []
    for page in pages:
        text = page.read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)]+)\)", text):
            path_part = target.split("#", 1)[0].strip()
            if not path_part or path_part.startswith(
                ("http://", "https://", "mailto:", "#")
            ):
                continue
            if not (page.parent / path_part).resolve().exists():
                missing.append(f"{page}: {target}")
    assert not missing, "Broken local documentation links:\n" + "\n".join(missing)

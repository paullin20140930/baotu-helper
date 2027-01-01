"""Build the plain-text release body consumed by the Windows update dialog."""
from pathlib import Path
import re


def notes(markdown, number):
    sections = re.split(r"^##[ \t]+", markdown, flags=re.MULTILINE)
    for section in sections[1:]:
        title, _, body = section.partition("\n")
        if title.strip() == number and body.strip():
            return re.sub(r"^- ", "• ", body.strip().replace("**", ""), flags=re.MULTILINE)
    return "本次更新暂无详细说明。请查看项目更新公告。"


if __name__ == "__main__":
    version = Path("windows/VERSION").read_text(encoding="utf-8").strip()
    text = notes(Path("docs/changelog.md").read_text(encoding="utf-8"), version)
    Path("dist/release-notes.txt").write_text(text + "\n", encoding="utf-8")

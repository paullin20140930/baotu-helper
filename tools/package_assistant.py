"""Pack a Windows x64 app folder using the pre-built launcher, CPython and wheels."""
from pathlib import Path
import tarfile
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
BUILD = DIST / "suite-build"
OUTPUT = DIST / "MHXY-Win7-x64.zip"


def build():
    tmp = OUTPUT.with_suffix(".tmp")
    with ZipFile(tmp, "w", ZIP_DEFLATED, compresslevel=6) as out:
        def put(name, data):
            out.writestr("MHXY/" + name, data)
        put("梦幻助手.exe", (BUILD / "Assistant.exe").read_bytes())
        put("windows/assistant.ico", (ROOT / "windows/assistant.ico").read_bytes())
        put("app.pyw", (ROOT / "app.pyw").read_bytes())
        for p in sorted((ROOT / "mhxy").rglob("*.py")):
            put(p.relative_to(ROOT).as_posix(), p.read_bytes())
        for p in (ROOT / "tests/fixtures/market").glob("*/*.jpg"):
            put("Samples/" + p.name, p.read_bytes())
        put("hotkeys/SuiteHotkeys.ahk", (ROOT / "windows/SuiteHotkeys.ahk").read_bytes())
        put("hotkeys/Hotkeys.ahk", (ROOT / "梦幻快捷键.ahk").read_bytes())
        with ZipFile(DIST / "Hotkeys-Win7.zip") as hk:
            for name in ("runtime/AutoHotkey64.exe", "runtime/license.txt", "SOURCE.txt"):
                put("hotkeys/" + Path(name).name, hk.read(name))
        with tarfile.open(BUILD / "python.tar.gz") as py:
            for member in py:
                name = member.name
                if not member.isfile() or "__pycache__" in name or name.startswith((
                    "python/Lib/site-packages/", "python/Lib/ensurepip/", "python/Lib/test/",
                    "python/include/", "python/libs/", "python/Scripts/")):
                    continue
                put(name, py.extractfile(member).read())
        wheels = sorted(BUILD.glob("*.whl"))
        if len(wheels) != 19:
            raise ValueError("Expected 17 market dependencies plus mss and pynput")
        for path in wheels:
            with ZipFile(path) as wheel:
                for name in wheel.namelist():
                    if not name.endswith("/") and ".data/" not in name:
                        put("python/Lib/site-packages/" + name, wheel.read(name))
        guide = (ROOT / "README.md").read_text().split("## 梦幻快捷键（独立脚本）")[0]
        put("使用说明.txt", guide.replace("\n", "\r\n").encode("utf-8-sig"))
    with ZipFile(tmp) as package:
        if package.testzip() is not None:
            raise ValueError("Package CRC error")
    tmp.replace(OUTPUT)
    print(OUTPUT, OUTPUT.stat().st_size)


if __name__ == "__main__":
    build()

"""Pack a Windows x64 app folder using the pre-built launcher, CPython and wheels."""
from pathlib import Path
from hashlib import sha256
import re
import shutil
import argparse
import tarfile
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
BUILD = DIST / "suite-build"
OUTPUT = DIST / "MHXY-Win7-x64.zip"


RUNTIME = BUILD / "runtime.zip"


def prepare_runtime():
    """Only the verified CPython archive and locked wheels go in the cache."""
    tmp = RUNTIME.with_suffix(".tmp")
    with ZipFile(tmp, "w", ZIP_DEFLATED, compresslevel=6) as out:
        def put(name, data):
            out.writestr("MHXY/" + name, data)

        with tarfile.open(BUILD / "python.tar.gz") as py:
            for member in py:
                name = member.name
                if not member.isfile() or "__pycache__" in name or name.startswith((
                    "python/Lib/site-packages/", "python/Lib/ensurepip/", "python/Lib/test/",
                    "python/include/", "python/libs/", "python/Scripts/")):
                    continue
                put(name, py.extractfile(member).read())
        # Only include verified versions, even if a previous build left old wheels.
        available = {sha256(p.read_bytes()).hexdigest(): p for p in BUILD.glob("*.whl")}
        for line in (ROOT / "windows/requirements.lock").read_text().splitlines():
            requirement, digest = line.split(" --hash=sha256:")
            if digest not in available:
                raise ValueError(f"Missing or invalid wheel: {requirement}")
            path = available[digest]
            with ZipFile(path) as wheel:
                for name in wheel.namelist():
                    if not name.endswith("/") and ".data/" not in name:
                        put("python/Lib/site-packages/" + name, wheel.read(name))
    tmp.replace(RUNTIME)


def build(reuse_runtime=False):
    launcher = (BUILD / "Assistant.exe").read_bytes()
    manifest = (ROOT / "windows/launcher.manifest").read_bytes().strip()
    if b'level="requireAdministrator"' not in manifest or manifest not in launcher:
        raise ValueError("Windows launcher manifest is stale. Run sh windows/build.sh before packaging.")
    if not reuse_runtime:
        prepare_runtime()
    tmp = OUTPUT.with_suffix(".tmp")
    shutil.copyfile(RUNTIME, tmp)
    with ZipFile(tmp, "a", ZIP_DEFLATED, compresslevel=6) as out:
        def put(name, data):
            out.writestr("MHXY/" + name, data)
        put("梦幻助手.exe", launcher)
        put("windows/VERSION", (ROOT / "windows/VERSION").read_bytes())
        put("windows/assistant.ico", (ROOT / "windows/assistant.ico").read_bytes())
        put("app.pyw", (ROOT / "app.pyw").read_bytes())
        for p in sorted((ROOT / "mhxy").rglob("*.py")):
            put(p.relative_to(ROOT).as_posix(), p.read_bytes())
        put("mhxy/notice.npz", (ROOT / "mhxy/notice.npz").read_bytes())
        put("mhxy/alert.wav", (ROOT / "mhxy/alert.wav").read_bytes())
        put("mhxy/stars.npz", (ROOT / "mhxy/stars.npz").read_bytes())
        put("mhxy/disha.npz", (ROOT / "mhxy/disha.npz").read_bytes())
        put("mhxy/tiangang.npz", (ROOT / "mhxy/tiangang.npz").read_bytes())
        put("mhxy/yacha_shapes.npz", (ROOT / "mhxy/yacha_shapes.npz").read_bytes())
        for p in (ROOT / "tests/fixtures/market").glob("*/*.jpg"):
            put("Samples/" + p.name, p.read_bytes())
        put("hotkeys/SuiteHotkeys.ahk", (ROOT / "windows/SuiteHotkeys.ahk").read_bytes())
        put("hotkeys/Hotkeys.ahk", (ROOT / "梦幻快捷键.ahk").read_bytes())
        with ZipFile(DIST / "Hotkeys-Win7.zip") as hk:
            for name in ("runtime/AutoHotkey64.exe", "runtime/license.txt", "SOURCE.txt"):
                put("hotkeys/" + Path(name).name, hk.read(name))
        # Keep the portable guide readable offline, in the same order as the homepage.
        home = (ROOT / "README.md").read_text(encoding="utf-8")
        pages = [home]
        for link in dict.fromkeys(re.findall(r"\]\((docs/[a-z]+\.md)\)", home)):
            pages.append((ROOT / link).read_text(encoding="utf-8"))
        guide = re.sub(r"\[([^\]]+)\]\((?!https?://)[^)]+\)", r"\1", "\n".join(pages))
        guide = guide.replace("← 返回功能首页\n\n", "")
        put("使用说明.txt", guide.replace("\n", "\r\n").encode("utf-8-sig"))
    with ZipFile(tmp) as package:
        if package.testzip() is not None:
            raise ValueError("Package CRC error")
    tmp.replace(OUTPUT)
    print(OUTPUT, OUTPUT.stat().st_size)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reuse-runtime", action="store_true",
                        help="Only for CI with an exact cache hit on runtime inputs")
    build(parser.parse_args().reuse_runtime)

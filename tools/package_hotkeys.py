"""Build a portable Windows launcher from the unmodified official AHK release."""
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
URL = "https://github.com/AutoHotkey/AutoHotkey/releases/download/v2.0.36/AutoHotkey_2.0.36.zip"
DIGEST = "1ee596f7ea09bef288de4576148b870ffc4a87927450efb0756e253d73fb545f"

LAUNCHER = r'''@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "AHK=runtime\AutoHotkey32.exe"
if /i "%PROCESSOR_ARCHITECTURE%"=="AMD64" set "AHK=runtime\AutoHotkey64.exe"
if defined PROCESSOR_ARCHITEW6432 set "AHK=runtime\AutoHotkey64.exe"
if not exist "%AHK%" goto missing
if not exist "Hotkeys.ahk" goto missing
echo Checking AutoHotkey v2 syntax...
"%AHK%" /ErrorStdOut /Validate "Hotkeys.ahk"
if not "%errorlevel%"=="0" goto failed
echo Testing ON and OFF states...
"%AHK%" /ErrorStdOut "Hotkeys.ahk" --self-test
if not "%errorlevel%"=="0" goto failed
echo Launching hotkeys. Minimize this window while playing.
"%AHK%" /ErrorStdOut "Hotkeys.ahk"
if not "%errorlevel%"=="0" goto failed
exit /b 0
:missing
echo Please extract the entire ZIP before launching.
goto stop
:failed
echo AutoHotkey failed with exit code %errorlevel%. Please keep the error above.
:stop
pause
exit /b 1
'''


def build(archive):
    if sha256(archive.read_bytes()).hexdigest() != DIGEST:
        raise ValueError(f"Expected the official release at {URL}")
    script = (ROOT / "梦幻快捷键.ahk").read_bytes()
    if script.decode("utf-8-sig").splitlines()[0] != "#Requires AutoHotkey v2.0":
        raise ValueError("Invalid AutoHotkey version directive")
    target = ROOT / "dist" / "Hotkeys-Win7.zip"
    target.parent.mkdir(exist_ok=True)
    with ZipFile(archive) as runtime, ZipFile(target, "w", ZIP_DEFLATED) as out:
        for name in ("AutoHotkey32.exe", "AutoHotkey64.exe", "license.txt"):
            out.writestr("runtime/" + name, runtime.read(name))
        out.write(ROOT / "tools/CheckHotkeys.vbs", "CheckHotkeys.vbs")
        out.writestr("Hotkeys.ahk", script)
        out.writestr("StartHotkeys.cmd", LAUNCHER.replace("\n", "\r\n").encode("ascii"))
        out.writestr("SOURCE.txt", URL + "\r\nhttps://github.com/AutoHotkey/AutoHotkey/tree/v2.0.36\r\n")
    return target


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))

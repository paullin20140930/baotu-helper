"""Portable Windows releases. The detached installer uses only the standard library."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from threading import Thread
from urllib.request import Request, urlopen
from zipfile import ZipFile

REPO = "paullin20140930/baotu-helper"
API = "https://api.github.com/repos/" + REPO + "/releases/latest"
ASSET = "MHXY-Win7-x64.zip"
LAUNCHER = "梦幻助手.exe"
VERSION = "windows/VERSION"
# These are application-owned. Never replace the portable folder itself.
PARTS = ("python", "mhxy", "hotkeys", "windows", "app.pyw", "使用说明.txt", LAUNCHER)
REQUIRED = (VERSION, LAUNCHER, "python/pythonw.exe", "app.pyw", "mhxy/desktop.py",
            "mhxy/update.py", "hotkeys/AutoHotkey64.exe", "使用说明.txt")


def version(value):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", value):
        raise ValueError("版本号格式无效")
    return tuple(map(int, value.split(".")))


def release(data, current):
    tag = data["tag_name"]
    if not tag.startswith("v") or data.get("draft") or data.get("prerelease"):
        raise ValueError("无效的正式版本")
    if version(tag[1:]) <= version(current):
        return None
    asset = next((a for a in data["assets"] if a["name"] == ASSET), None)
    if not asset or not re.fullmatch("sha256:[0-9a-f]{64}", asset.get("digest") or ""):
        raise ValueError("发布包或 SHA-256 校验值尚未就绪，请稍后再试")
    if not 0 < asset["size"] <= 512 * 1024**2:
        raise ValueError("安装包大小异常")
    return dict(number=tag[1:], notes=(data.get("body") or "").strip(),
                digest=asset["digest"][7:], size=asset["size"],
                url=f"https://github.com/{REPO}/releases/download/{tag}/{ASSET}")


def latest(current):
    request = Request(API, headers={"User-Agent": "MHXY-Assistant/" + current})
    with urlopen(request, timeout=12) as response:
        return release(json.loads(response.read(2**20)), current)


def download(info, dest, progress):
    digest = hashlib.sha256()
    count = 0
    with urlopen(info["url"], timeout=30) as response, dest.open("xb") as out:
        while True:
            block = response.read(512 * 1024)
            if not block:
                break
            count += len(block)
            if count > info["size"]:
                raise ValueError("下载大小超过发布记录")
            digest.update(block)
            out.write(block)
            progress(f"正在下载  {count * 100 // info['size']}%")
    if count != info["size"] or digest.hexdigest() != info["digest"]:
        raise ValueError("安装包不完整或 SHA-256 校验失败，未安装")


def unpack(archive, work, number):
    with ZipFile(archive) as package:
        names = set()
        total = 0
        for item in package.infolist():
            parts = item.filename.split("/")
            total += item.file_size
            if (total > 1024**3 or len(parts) < 3 and parts[-1] not in PARTS
                    or parts[0] != "MHXY" or parts[1] not in PARTS + ("Samples",)
                    or any(not p or p in (".", "..") or p.endswith((" ", "."))
                           or re.search(r'[\\:*?"<>|]', p) for p in parts)
                    or item.filename.casefold() in names):
                raise ValueError("安装包包含异常路径或大小")
            names.add(item.filename.casefold())
        for name in REQUIRED:
            if package.getinfo("MHXY/" + name).file_size == 0:
                raise ValueError("安装包缺少文件 " + name)
        if package.read("MHXY/" + VERSION).decode().strip() != number:
            raise ValueError("包内版本与发布版本不一致")
        package.extractall(work)


def prepare(base, info, progress):
    work = Path(tempfile.mkdtemp(prefix=".mhxy-update-", dir=str(base.parent)))
    try:
        archive = work / ASSET
        download(info, archive, progress)
        progress("校验通过，正在解压…")
        unpack(archive, work, info["number"])
        archive.unlink()
        # Run outside the installation so Windows can release all old DLLs.
        shutil.copytree(base / "python", work / "runner",
                        ignore=shutil.ignore_patterns("site-packages", "__pycache__"))
        shutil.copyfile(base / "mhxy/update.py", work / "install.py")
        return work
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise


def detach(base, work):
    proc = subprocess.Popen([str(work / "runner/pythonw.exe"), "-I", "-B",
                             str(work / "install.py"), str(base), str(os.getpid())],
                            cwd=str(work))
    for _ in range(100):
        if (work / "waiting").exists():
            return
        if proc.poll() is not None:
            raise RuntimeError("更新程序无法启动")
        time.sleep(.05)
    proc.terminate()
    proc.wait(timeout=5)
    raise RuntimeError("更新程序启动超时")


def valid_restart(base, work):
    return (work.parent == base.parent and work.name.startswith(".mhxy-update-")
            and work.resolve() == work and (work / "waiting").is_file()
            and (work / "backup").is_dir() and not (work / "done").exists())


def ensure_admin(base, work, retried=False):
    """Before acquiring the singleton mutex, elevate legacy non-admin restarts.

    The older installer watches this process until it sees ready. Keep the
    bootstrap alive until it has acknowledged the elevated child's startup.
    """
    if not valid_restart(base, work):
        raise RuntimeError("更新重启目录无效")
    shell = ctypes.windll.shell32
    if shell.IsUserAnAdmin():
        return True
    if retried:
        raise RuntimeError("未获得管理员权限")
    execute = shell.ShellExecuteW
    execute.restype = ctypes.c_void_p
    args = subprocess.list2cmdline(["-E", "-s", "-B", str(base / "app.pyw"),
                                   "--resume-update", str(work)])
    result = execute(None, "runas", str(base / "python/pythonw.exe"), args, str(base), 1)
    if not result or result <= 32:
        raise RuntimeError("未允许管理员启动")
    for _ in range(600):
        if (work / "done").exists() or not work.exists():
            return False
        time.sleep(.1)
    raise RuntimeError("等待管理员启动超时")


def cleanup_update(work):
    for _ in range(120):
        time.sleep(.5)
        if (work / "done").is_file():
            break
    else:
        return
    # A DLL or the working directory may still be locked after pythonw exits.
    # Keep retrying even if a partial removal already deleted the done marker.
    for _ in range(30):
        try:
            (work / "runner/pythonw.exe").unlink(missing_ok=True)
            shutil.rmtree(work)
            return
        except OSError:
            if not work.exists():
                return
            time.sleep(.25)


def confirm_start(base, work):
    if not valid_restart(base, work):
        return
    marker = work / "hotkeys"
    mode = marker.read_text(encoding="ascii") if marker.is_file() else ""
    (work / "ready").touch()

    Thread(target=cleanup_update, args=(work,), daemon=True).start()
    return mode if mode in ("on", "off") else None


def reset_acl(path):
    if os.name != "nt":
        return

    subprocess.run(
        [
            "icacls",
            str(path),
            "/reset",
            "/T",
            "/Q",
        ],
        check=True,
        capture_output=True,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )

def swap(base, work, start):
    backup = work / "backup"
    backup.mkdir()
    moved = []
    try:
        for name in PARTS:
            (base / name).rename(backup / name)
            moved.append(name)
            (work / "MHXY" / name).rename(base / name)

            # Restore inherited Windows permissions.
            reset_acl(base / name)

        start()
    except Exception:
        for name in reversed(moved):
            if (base / name).exists():
                (base / name).rename(work / "MHXY" / name)
            (backup / name).rename(base / name)
        raise


def restart(base, work):
    # Launch the same entry point directly so failures can be observed before
    # committing the new files. The normal desktop shortcut remains unchanged.
    proc = subprocess.Popen([str(base / "python/pythonw.exe"), "-E", "-s", "-B", "app.pyw"],
                            cwd=str(base), env=dict(os.environ, MHXY_UPDATE_WORK=str(work)))
    for _ in range(450):
        if proc.poll() is not None:
            raise RuntimeError("新版本启动失败")
        if (work / "ready").exists():
            return
        time.sleep(.1)
    proc.terminate()
    proc.wait(timeout=10)
    raise RuntimeError("新版本启动超时")


def install(base, work, pid):
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x100000, False, pid)
    if not handle:
        raise RuntimeError("无法等待助手退出")
    try:
        (work / "waiting").touch()
        if kernel.WaitForSingleObject(ctypes.c_void_p(handle), 60000) != 0:
            raise RuntimeError("助手未完全退出")
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))
    # The launcher also waits on pythonw and may briefly still lock the EXE.
    for attempt in range(30):
        try:
            swap(base, work, lambda: restart(base, work))
            break
        except PermissionError:
            if attempt == 29 or any((work / "backup").iterdir()):
                raise
            (work / "backup").rmdir()
            time.sleep(.2)
    (work / "done").touch()


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    workdir = Path(__file__).resolve().parent
    try:
        install(folder, workdir, int(sys.argv[2]))
    except Exception as error:
        if os.environ.get("MHXY_INSTALLER_TEST") == "1":
            import traceback
            (workdir / "installer-error.txt").write_text(traceback.format_exc(), encoding="utf8")
            sys.exit(1)
        if not (workdir / "waiting").exists():
            sys.exit(1)
        ctypes.windll.user32.MessageBoxW(None, f"更新失败：{error}\n请检查安装目录。备份位置：{workdir}",
                                        "梦幻助手", 16)
        if (folder / LAUNCHER).is_file() and not any((workdir / "backup").glob("*")):
            subprocess.Popen([str(folder / LAUNCHER)], cwd=str(folder))

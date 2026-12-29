"""Folder monitoring and interactive capture for the active market page."""
import ctypes
from datetime import datetime
import json
import os
from pathlib import Path
import sys
from uuid import uuid4

from PIL import ImageGrab

SETTINGS = Path(os.environ.get("APPDATA") or Path.home()) / "MHXY" / "market.json"
EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}


def valid_box(box):
    return (isinstance(box, (list, tuple)) and len(box) == 4
            and all(type(x) is int for x in box)
            and box[2] - box[0] >= 80 and box[3] - box[1] >= 40)


def load_settings(file=SETTINGS):
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
        folder = Path(data["folder"])
        box = data.get("box")
        return (folder if folder.is_absolute() else None, tuple(box) if valid_box(box) else None,
                data.get("program"))
    except (OSError, ValueError, TypeError, KeyError):
        return None, None, None


def save_settings(folder, box, program, file=SETTINGS):
    file.parent.mkdir(parents=True, exist_ok=True)
    temp = file.with_suffix(".tmp")
    temp.write_text(json.dumps({"folder": str(folder), "box": box, "program": program}), encoding="utf-8")
    temp.replace(file)


def save_capture(folder, box):
    if not valid_box(box):
        raise ValueError("请先框选摊位区域")
    image = ImageGrab.grab(bbox=box, all_screens=True)
    return save_image(folder, image)


def selection(x, y, end_x, end_y, size):
    box = (max(0, min(x, end_x)), max(0, min(y, end_y)),
           min(size[0], max(x, end_x)), min(size[1], max(y, end_y)))
    return box if valid_box(box) else None


def save_image(folder, image):
    path = folder / (datetime.now().strftime("market_%Y%m%d_%H%M%S_%f_") + uuid4().hex[:8] + ".png")
    temp = path.with_suffix(".part")
    try:
        image.save(temp, format="PNG")
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)
    return path


def snapshot(folder):
    result = {}
    for path in folder.iterdir():
        if path.suffix.lower() in EXTENSIONS and path.is_file():
            try:
                stat = path.stat()
                result[path] = (stat.st_size, stat.st_mtime_ns)
            except FileNotFoundError:
                continue
    return result


class FolderWatch:
    """Ignore pre-existing images until manual import. Wait for a stable write."""
    def __init__(self, folder):
        self.folder = folder
        self.done = snapshot(folder)
        self.previous = {}

    def ready(self):
        current = snapshot(self.folder)
        ready = [p for p, stamp in current.items() if stamp[0] and
                 stamp == self.previous.get(p) and self.done.get(p) != stamp]
        self.previous = current
        return sorted(ready)

    def mark(self, paths):
        for path in paths:
            if path in self.previous:
                self.done[path] = self.previous[path]


def s_down():
    if sys.platform != "win32":
        return False
    return bool(ctypes.windll.user32.GetAsyncKeyState(ord("S")) & 0x8000)


def window_program(box=None):
    """Identify the app under the selected rectangle, or the foreground app."""
    if sys.platform != "win32":
        return None
    from ctypes import wintypes
    user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
    if box:
        x, y, right, bottom = box
        user.WindowFromPoint.restype = wintypes.HWND
        hwnd = user.WindowFromPoint(wintypes.POINT((x + right) // 2, (y + bottom) // 2))
    else:
        user.GetForegroundWindow.restype = wintypes.HWND
        hwnd = user.GetForegroundWindow()
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    if pid.value in (0, os.getpid()):
        return None
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        size = wintypes.DWORD(32768)
        path = ctypes.create_unicode_buffer(size.value)
        if kernel.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, path, ctypes.byref(size)):
            return path.value.casefold()
    finally:
        kernel.CloseHandle(wintypes.HANDLE(handle))
    return None


def can_capture(program, box):
    if not program or sys.platform != "win32":
        return False
    if any(ctypes.windll.user32.GetAsyncKeyState(k) & 0x8000 for k in (16, 17, 18, 91, 92)):
        return False
    return window_program() == program and (box is None or window_program(box) == program)

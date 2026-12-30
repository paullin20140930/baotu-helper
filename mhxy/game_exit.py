"""Recognize the in-game exit prompt before addressing its leftmost button."""
import ctypes
from ctypes import wintypes
import time


def exit_point(rows, image):
    headings, buttons, neighbors = [], [], []
    for box, text, score in rows or ():
        if score < .80:
            continue
        text = "".join(text.split())
        left, top = box[0]
        right, bottom = box[2]
        if "确定要退出游戏" in text:
            headings.append(((left + right) / 2, top))
        elif text.startswith("退出游戏") and text[4:] in (
                "", "到主界面", "到主界面继续游戏", "到主界面继续游戏离线保护",
                "到主界面继续游戏离线保护藏宝阁"):
            n = (len(text) + 1) // 4
            width = (right - left) / n
            buttons.append((int(left + width / 2), int((top + box[3][1]) / 2), width, n))
        elif text.startswith(("到主界面", "继续游戏")):
            neighbors.append((left, (top + bottom) / 2))
    hits = []
    for x, y, width, n in buttons:
        if not (25 <= width <= 240 and 0 < x < image.width and 0 < y < image.height):
            continue
        if not any(1.2 * width < hx - x < 4 * width and 3 * width < y - hy < 9 * width
                   for hx, hy in headings):
            continue
        if n == 1 and not any(0 < nx - x < 3 * width and abs(ny - y) < width / 3
                              for nx, ny in neighbors):
            continue
        radius = int(width / 3)
        patch = image.crop((x-radius, y-5, x+radius, y+6))
        if sum(r > 110 and r > g * 1.5 and r > b * 1.25
               for r, g, b in patch.getdata()) > patch.width * patch.height * .18:
            hits.append((x, y))
    return hits[0] if len(hits) == 1 else None


def bounds(user, handle):
    rect = wintypes.RECT()
    if user.GetWindowRect(handle, ctypes.byref(rect)):
        return rect.left, rect.top, rect.right, rect.bottom


def confirm(hwnd, client, identity, engine):
    from PIL import ImageGrab, ImageChops
    import numpy as np

    user = ctypes.windll.user32
    handle = wintypes.HWND(hwnd)
    user.GetForegroundWindow.restype = user.WindowFromPoint.restype = wintypes.HWND
    user.GetAncestor.restype = wintypes.HWND
    if user.IsIconic(handle):
        user.ShowWindowAsync(handle, 9)
    user.SetForegroundWindow(handle)
    for _ in range(2):
        time.sleep(.55)
        if identity(hwnd) != client or user.GetForegroundWindow() != hwnd:
            return
        box = bounds(user, handle)
        if not box:
            return
        image = ImageGrab.grab(bbox=box, all_screens=True)
        rows, _ = engine(np.asarray(image)[:, :, ::-1].copy())
        point = exit_point(rows, image)
        if not point:
            continue
        x, y = point
        screen = wintypes.POINT(box[0] + x, box[1] + y)
        patch = (x-15, y-5, x+15, y+5)
        current = ImageGrab.grab(bbox=tuple(v + box[i % 2] for i, v in enumerate(patch)),
                                 all_screens=True)
        if ImageChops.difference(image.crop(patch), current).getbbox():
            return
        child = wintypes.HWND(user.WindowFromPoint(screen))
        if (not child.value or user.GetAncestor(child, 2) != hwnd
                or identity(hwnd) != client or user.GetForegroundWindow() != hwnd
                or bounds(user, handle) != box or not user.ScreenToClient(child, ctypes.byref(screen))):
            return
        coords = (screen.y << 16) | (screen.x & 0xffff)
        if user.PostMessageW(child, 0x0201, 1, coords):  # WM_LBUTTONDOWN
            return bool(user.PostMessageW(child, 0x0202, 0, coords))
        return

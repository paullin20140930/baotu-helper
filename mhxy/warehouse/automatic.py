"""One wheel notch per confirmed, stable warehouse page."""
import ctypes
from ctypes import wintypes
from time import monotonic

import numpy as np

from ..capture import capture_region
from ..game import caption, identity, window_pid
from .recognition import cells, distance, empty, locate


class AutoScan:
    def __init__(self):
        self.target = self.point = self.previous = None
        self.visited = set()
        self.skipped = set()
        self.last = self.last_label = None
        self.rolls = 0
        self.deadline = monotonic() + 8

    def guard(self):
        user = ctypes.windll.user32
        hwnd, pid, title, left, top, _, _ = self.target
        point = wintypes.POINT()
        rect = wintypes.RECT()
        if (user.GetForegroundWindow() != hwnd or window_pid(hwnd) != pid or caption(hwnd) != title
                or not user.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
                or (rect.left, rect.top) != (left, top)):
            raise RuntimeError("游戏窗口或角色已改变")
        if self.point:
            if not user.GetCursorPos(ctypes.byref(point)) or (point.x, point.y) != self.point:
                raise RuntimeError("鼠标已移动")
            user.WindowFromPoint.restype = user.GetAncestor.restype = wintypes.HWND
            child = user.WindowFromPoint(point)
            if user.GetAncestor(wintypes.HWND(child), 2) != hwnd:
                raise RuntimeError("仓库滚动区域被遮挡")

    def capture(self):
        user = ctypes.windll.user32
        if not self.target:
            user.GetForegroundWindow.restype = wintypes.HWND
            hwnd = user.GetForegroundWindow()
            rect = wintypes.RECT()
            if not hwnd or not identity(hwnd) or not user.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect)):
                raise RuntimeError("请先切到目标游戏窗口")
            pid, title = window_pid(hwnd), caption(hwnd)
            # A maximized Win7 window can have a border outside the desktop.
            left = max(rect.left, user.GetSystemMetrics(76))
            top = max(rect.top, user.GetSystemMetrics(77))
            image = capture_region(left, top, rect.right, rect.bottom)
            origin = locate(image)
            if origin is None:
                return None
            x, y = origin
            # Empty strip to the right of 仓库设置, above the backpack.
            if x+550 >= image.width or y < 86 or x < 4:
                raise RuntimeError("请完整显示游戏窗口和仓库")
            self.target = (hwnd, pid, title, rect.left, rect.top, left+x, top+y)
            self.guard()
            self.point = left+x+544, top+y-45
            if not user.SetCursorPos(*self.point):
                raise RuntimeError("无法定位仓库灰色区域")
            self.guard()
            return None
        self.guard()
        x, y = self.target[-2:]
        image = capture_region(x-4, y-86, x+554, y+205)
        if locate(image) != (4, 86):
            raise RuntimeError("仓库已关闭或移动")
        return image.crop((4, 56, 257, 288))

    def tick(self, read, save):
        if monotonic() >= self.deadline:
            return "页码未变化或未稳定，请核对进度"
        image = self.capture()
        if image is None:
            return
        sig = np.asarray(image, dtype=np.int16)
        previous, self.previous = self.previous, sig
        if previous is None or not stable(previous, sig):
            return
        if self.last_label is not None and np.array_equal(sig[:30], self.last_label):
            return
        page = read(image.crop((14, 1, 121, 25)))
        if page is None or page == self.last:
            return
        if page in self.visited:
            return "已回到扫描过的仓库"
        if self.last is not None and page != self.last+1 and page != 1:
            return "页码不连续，请核对进度"
        items = cells(image, (0, 30))
        self.guard()
        if all(empty(item) for item in items):
            self.skipped.add(page)
        else:
            save(page, items)
        self.visited.add(page)
        self.last = page
        self.last_label = sig[:30].copy()
        if len(self.visited) == 20 or self.rolls >= 20:
            return "已扫描 20 页" if len(self.visited) == 20 else "已达到滚动上限"
        # Classification can take time. Check the page and focus again before input.
        if not stable(sig, np.asarray(self.capture(), dtype=np.int16)):
            return "仓库画面已改变，请核对进度"
        self.guard()
        self.rolls += 1
        ctypes.windll.user32.mouse_event(0x0800, 0, 0, -120, 0)
        self.previous = None
        self.deadline = monotonic() + 4


def stable(before, after):
    return distance(before[:30], after[:30]) <= .5 and distance(before[30:], after[30:]) <= 1.5

"""One wheel notch per confirmed, stable warehouse page."""
import ctypes
import os
from pathlib import Path
from datetime import datetime
from ctypes import wintypes
from time import monotonic

import numpy as np

from ..capture import capture_region
from ..game import caption, identity, window_pid
from .recognition import cells, distance, empty, locate


def selected_tab(image, origin):
    """Identify the single depressed tab by its rim and dark inset, not its text."""
    rgb = np.asarray(image)
    x, y = origin
    hits = []
    for i in range(20):
        left, top = (x + 21*i, y + 211) if i < 7 else (x + 8 + 21*(i-7), y + 252)
        patch = rgb[top:top+4, left+4:left+15, 2]
        if patch.shape != (4, 11):
            continue
        rim, inset = np.median(patch[0]), np.median(patch[1:])
        if 115 <= rim <= 185 and inset < 95 and rim - inset > 55:
            hits.append(i+1)
    return hits[0] if len(hits) == 1 else None


class AutoScan:
    def __init__(self):
        self.target = self.point = self.previous = None
        self.visited = set()
        self.skipped = set()
        self.last = self.tab = self.previous_tab = None
        self.rolls = 0
        self.deadline = monotonic() + 12
        self.retries = 0
        self.log_path = Path(os.environ.get("APPDATA") or Path.home()) / "MHXY" / "warehouse_debug" / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".log")
        self.log("开始自动录入")

    def log(self, message):
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(datetime.now().isoformat(timespec="milliseconds") + " " + message + "\n")
        except OSError:
            pass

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
            # Keep the user-selected wheel position; never move the cursor.
            if x+550 >= image.width or y < 86 or x < 4:
                raise RuntimeError("请完整显示游戏窗口和仓库")
            self.target = (hwnd, pid, title, rect.left, rect.top, left+x, top+y)
            self.guard()
            point = wintypes.POINT()
            if not user.GetCursorPos(ctypes.byref(point)):
                raise RuntimeError("无法读取鼠标位置")
            self.point = (point.x, point.y)
            self.log("仓库定位成功，鼠标位置：%s" % (self.point,))
            self.guard()
            return None
        self.guard()
        x, y = self.target[-2:]
        image = capture_region(x-4, y-86, x+554, y+275)
        if locate(image) != (4, 86):
            raise RuntimeError("仓库已关闭或移动")
        self.tab = selected_tab(image, (4, 86))
        return image.crop((4, 56, 257, 288))

    def roll(self):
        self.guard()
        ctypes.windll.user32.mouse_event(0x0800, 0, 0, -120, 0)
        self.rolls += 1
        self.log("发送滚轮 -120，第%d次，重试%d" % (self.rolls, self.retries))
        self.previous = None
        self.deadline = monotonic() + 4

    def tick(self, read, save):
        image = self.capture()
        expired = monotonic() >= self.deadline
        if image is None:
            if expired:
                return "未定位仓库，请核对窗口"
            return
        sig = np.asarray(image, dtype=np.int16)
        previous, self.previous = self.previous, sig
        prior_tab, self.previous_tab = self.previous_tab, self.tab
        if previous is None or prior_tab != self.tab or not stable(previous, sig):
            if expired:
                return "画面未稳定，请核对进度"
            return
        tab = self.tab
        if self.last is None:
            page = read(image.crop((14, 1, 121, 25)))
            self.log("首仓识别：%s，选中页签：%s" % (page, tab))
            if page is None or (tab is not None and tab != page):
                if expired:
                    return "无法识别首仓页码或与页签不符，请核对仓库"
                return
        elif tab is None:
            if expired:
                return "无法确认翻页，请完整显示仓库下方的页签"
            return
        elif tab == self.last:
            if expired:
                if self.retries >= 2 or self.rolls >= 20:
                    return "已录入%d页；页码停在%d，请核对是否末页" % (len(self.visited), self.last)
                self.retries += 1
                self.roll()
            return
        else:
            page = self.last + 1
            if tab != page:
                return "页签不连续，请核对进度"
        items = cells(image, (0, 30))
        self.guard()
        # Verify the page again before replacing existing inventory.
        if not stable(sig, np.asarray(self.capture(), dtype=np.int16)) or self.tab != tab:
            return "仓库画面已改变，请核对进度"
        self.guard()
        is_empty = len(items) == 20 and all(empty(item) for item in items)
        if is_empty:
            # Confirm the preceding stable frame also contained no items.
            from PIL import Image
            prior_items = cells(Image.fromarray(previous.astype(np.uint8)), (0, 30))
            if not all(empty(item) for item in prior_items):
                if expired:
                    return "空仓画面未稳定，请核对进度"
                return
        save(page, items)
        if is_empty:
            self.skipped.add(page)  # Tracks confirmed empty pages for the UI.
        self.visited.add(page)
        self.last = page
        self.retries = 0
        self.log("仓库%d保存成功，空页=%s" % (page, page in self.skipped))
        if is_empty:
            return "已录入%d页，第%d页为空，录入结束" % (len(self.visited), page)
        if page == 20 or len(self.visited) == 20 or self.rolls >= 20:
            return "已录入%d页，停止滚动" % len(self.visited)
        if not stable(sig, np.asarray(self.capture(), dtype=np.int16)) or self.tab != tab:
            return "仓库画面已改变，请核对进度"
        self.roll()


def stable(before, after):
    return distance(before[:30], after[:30]) <= .5 and distance(before[30:], after[30:]) <= 1.5

"""Observe only the selected foreground game window. Never inject input."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Event, Thread
from time import monotonic, strftime
import tkinter as tk
from tkinter import filedialog

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageTk

from .desktop import BG, JADE, MUTED, button, label
from .notice import Notices, chat_area
from .markers import Markers, bounds
from .ocr import create_engine
from .tiandi import Tiandi
from .yacha import Alerts, Detector


def foreground():
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    hwnd = user.GetForegroundWindow()
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return hwnd, pid.value


def region(target):
    if foreground() != target:
        return None
    user = ctypes.windll.user32
    hwnd = wintypes.HWND(target[0])
    rect, origin = wintypes.RECT(), wintypes.POINT()
    if not user.GetClientRect(hwnd, ctypes.byref(rect)) or not user.ClientToScreen(hwnd, ctypes.byref(origin)):
        return None
    if rect.right < 100 or rect.bottom < 100 or user.IsIconic(hwnd):
        return None
    return origin.x, origin.y, rect.right, rect.bottom


def watch_chat(stop, events, target):
    try:
        import mss
        notices = Notices(create_engine())
        with mss.mss() as screen:
            while not stop.is_set():
                area = region(target)
                if area:
                    x, y, w, h = chat_area(area)
                    shot = screen.grab(dict(left=x, top=y, width=w, height=h))
                    rgb = cv2.cvtColor(np.asarray(shot), cv2.COLOR_BGRA2RGB)
                    maps = notices.update(rgb, monotonic())
                    if maps:
                        events.put(("notice", maps))
                stop.wait(.08)
    except Exception as exc:
        events.put(("chat_error", str(exc)))


def observe(stop, events, target, path, mode, filters=(), chat=False):
    try:
        detector = Tiandi(*filters) if mode == "天地" else Detector(create_engine())
        if path:
            with Image.open(path) as image:
                frame = image.convert("RGB")
            hits = detector.detect(np.asarray(frame), limit=None)
            maps = Notices(detector.engine).update(np.asarray(frame), monotonic(), screenshot=True) if chat else []
            events.put(("image", frame, hits, getattr(detector, "names", []), maps))
            return
        import mss
        with mss.mss() as screen:
            while not stop.is_set():
                if not events.empty():
                    stop.wait(.01)
                    continue
                area = region(target)
                if not area:
                    events.put(("idle",))
                    stop.wait(.15)
                    continue
                x, y, w, h = area
                start = monotonic()
                grab = screen.grab(dict(left=x, top=y, width=w, height=h))
                hits = detector.detect(cv2.cvtColor(np.asarray(grab), cv2.COLOR_BGRA2RGB))
                elapsed = monotonic() - start
                events.put(("frame", area, hits, elapsed, getattr(detector, "names", [])))
                stop.wait(max(0, .04-elapsed))
    except Exception as exc:
        events.put(("error", str(exc)))


class Yacha:
    mode = "梦魇夜叉"

    def __init__(self, frame, mode="梦魇夜叉"):
        self.mode = mode
        self.frame = frame
        self.timer = self.stop_event = self.overlay = None
        self.target = None
        bar = tk.Frame(frame, bg=BG)
        bar.pack(fill="x", padx=22, pady=16)
        self.start = button(bar, "开始监控", self.toggle)
        self.start.pack(side="left")
        self.file = button(bar, "测试截图", self.test_image, MUTED)
        self.file.pack(side="left", padx=10)
        self.sound = tk.BooleanVar(value=True)
        tk.Checkbutton(bar, text="发现时响铃", variable=self.sound, bg=BG).pack(side="left")
        button(bar, "试听", self.play_sound, MUTED).pack(side="left", padx=6)
        self.audio_status = label(bar, "", 10, MUTED)
        self.audio_status.pack(side="left")
        self.history = []
        self.chat = tk.BooleanVar(value=mode == "梦魇夜叉")
        self.options = []
        if mode == "梦魇夜叉":
            option = tk.Checkbutton(bar, text="系统公告提醒", variable=self.chat, bg=BG)
            option.pack(side="left")
            self.options.append(option)
            self.recent = label(frame, "公告记录 · 暂无", 10, JADE)
            self.recent.pack(anchor="w", padx=22, pady=4)
        if mode == "天地":
            filters = tk.Frame(frame, bg=BG)
            filters.pack(fill="x", padx=22, pady=(0, 10))
            self.sky = tk.BooleanVar(value=True)
            self.earth = tk.BooleanVar(value=True)
            for title, var in [("天罡星", self.sky), ("地煞星", self.earth)]:
                option = tk.Checkbutton(filters, text=title, variable=var, bg=BG)
                option.pack(side="left", padx=3)
                self.options.append(option)
        self.status = label(frame, "", 12, JADE, "bold")
        self.status.pack(anchor="w", padx=22)
        label(frame, "开始后请在 3 秒内切回游戏。监控前台游戏窗口，切走自动暂停。", 10, MUTED).pack(anchor="w", padx=22, pady=6)
        self.preview = label(frame, "", 14, MUTED)
        self.preview.pack(expand=True, fill="both", padx=22, pady=12)
        self.leave()

    def leave(self):
        if self.timer is not None:
            self.frame.after_cancel(self.timer)
        if self.stop_event:
            self.stop_event.set()
        if self.overlay:
            self.overlay.destroy()
        self.timer = self.stop_event = self.overlay = self.target = None
        self.clear_marks()
        self.start.configure(text="开始监控")
        self.file.configure(state="normal")
        for option in getattr(self, "options", ()):
            option.configure(state="normal")
        self.preview.configure(image="", text=f"{self.mode} · 发现时标出名字的位置，请手动操作。")
        self.preview.image = None
        self.status.configure(text="未监控 · 可先测试一张游戏截图")
        return True

    def play_sound(self):
        if sys.platform != "win32":
            self.frame.bell()
            return
        try:
            import winsound
            winsound.PlaySound(str(Path(__file__).with_name("alert.wav")),
                               winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            self.audio_status.configure(text="")
        except (ImportError, RuntimeError, OSError):
            self.audio_status.configure(text="提示音播放失败，请检查音频设备和安装包")
            self.frame.bell()

    def notify(self, hits):
        if self.sound.get() and self.alerts.update(hits, monotonic()):
            self.play_sound()

    def toggle(self):
        if self.stop_event:
            self.leave()
        elif sys.platform == "win32":
            self.begin(None)
        else:
            self.status.configure(text="实时监控需要 Windows，可使用测试截图。")

    def test_image(self):
        path = filedialog.askopenfilename(filetypes=[("游戏截图", "*.png *.jpg *.jpeg *.bmp *.webp")])
        if path:
            self.begin(path)

    def begin(self, path):
        self.filters = ()
        if self.mode == "天地":
            self.filters = (self.sky.get(), self.earth.get())
            if not any(self.filters):
                self.status.configure(text="请至少勾选天罡星或地煞星。")
                return
            for option in self.options:
                option.configure(state="disabled")
        if self.chat.get():
            self.options[0].configure(state="disabled")
        self.stop_event = Event()
        self.events = Queue()
        self.alerts = Alerts()
        self.file.configure(state="disabled")
        self.start.configure(text="停止")
        self.preview.configure(image="", text="等待识别…")
        self.preview.image = None
        self.countdown(0 if path else 3, path)

    def countdown(self, seconds, path):
        self.timer = None
        if seconds:
            self.status.configure(text=f"{seconds} 秒后绑定前台窗口，请切回游戏")
            self.timer = self.frame.after(1000, self.countdown, seconds-1, path)
            return
        if not path:
            self.target = foreground()
            if self.target[1] in (0, os.getpid()) or not region(self.target):
                self.leave()
                self.status.configure(text="没有选中外部窗口，请重新开始并切回游戏。")
                return
        self.status.configure(text="正在加载本地识别模型…")
        if self.chat.get() and not path:
            Thread(target=watch_chat, args=(self.stop_event, self.events, self.target), daemon=True).start()
        Thread(target=observe, args=(self.stop_event, self.events, self.target, path,
                                     self.mode, self.filters, self.chat.get()), daemon=True).start()
        self.poll()

    def record_notice(self, maps, live):
        stamp = strftime("%H:%M:%S") if live else "截图"
        self.history = ([f"{stamp} {name}" for name in reversed(maps)] + self.history)[:3]
        self.recent.configure(text="夜叉公告 · " + "    |    ".join(self.history))
        if live:
            expiry = monotonic() + 10
            self.banners = (self.banners + [(expiry, name) for name in maps])[-3:]
        if self.sound.get():
            self.play_sound()

    def poll(self):
        self.timer = None
        try:
            event = self.events.get_nowait()
        except Empty:
            event = None
        if self.area and region(self.target) != self.area:
            self.clear_marks()
        if event:
            if event[0] == "error":
                self.leave()
                self.status.configure(text="识别失败：" + event[1])
                return
            if event[0] == "image":
                self.leave()
                self.show_image(*event[1:4])
                if len(event) > 4 and event[4]:
                    self.record_notice(event[4], False)
                else:
                    self.notify(event[2])
                return
            if event[0] == "notice":
                self.area = region(self.target)
                self.record_notice(event[1], True)
            elif event[0] == "chat_error":
                self.recent.configure(text="公告监控失败：" + event[1])
            elif event[0] == "idle" or region(self.target) != event[1]:
                self.clear_marks()
                self.status.configure(text="已暂停 · 切回绑定窗口后自动继续")
            else:
                _, area, hits, elapsed, names = event
                self.area = area
                self.markers.update(hits, names, monotonic())
                self.status.configure(text=f"监控中 · {self.describe_hits(hits, names)} · 截取及识别 {elapsed*1000:.0f} ms")
                self.preview.configure(text="已在游戏中标记名牌" if hits else f"正在寻找{self.mode}…")
                self.notify(hits)
        if self.area:
            visible = self.markers.visible(monotonic())
            now = monotonic()
            self.banners = [(end, name) for end, name in self.banners if end > now]
            self.banner = ("夜叉刷新  ·  " + "、".join(name for _, name in self.banners)
                           if self.banners else "")
            if (visible, self.banner) != self.drawn:
                self.drawn = (visible, self.banner)
                self.mark(self.area, [v[0] for v in visible], [v[1] for v in visible],
                          [v[2] for v in visible])
        self.timer = self.frame.after(15, self.poll)

    def clear_marks(self):
        self.area = None
        self.banner = ""
        self.banners = []
        self.drawn = []
        self.markers = Markers()
        if self.overlay:
            self.overlay.withdraw()

    def describe_hits(self, hits, names):
        result = "、".join(dict.fromkeys(names)) or self.mode
        return f"疑似{result} {len(hits)} 处"

    def show_image(self, image, hits, names):
        draw = ImageDraw.Draw(image)
        for i, box in enumerate(hits):
            draw.rectangle(bounds(box, names[i] if names else "", image.size), outline="#ff3545", width=3)
        image.thumbnail((self.frame.winfo_width()-50, max(100, self.frame.winfo_height()-165)))
        self.preview.image = ImageTk.PhotoImage(image, master=self.frame)
        self.preview.configure(image=self.preview.image, text="")
        self.status.configure(text=f"截图测试 · {self.describe_hits(hits, names)}")

    def mark(self, area, hits, names=(), pulses=()):
        if not hits and not self.banner:
            if self.overlay:
                self.overlay.withdraw()
            return
        if not self.overlay:
            win = self.overlay = tk.Toplevel(self.frame)
            win.withdraw()
            win.overrideredirect(True)
            win.attributes("-topmost", True, "-transparentcolor", "#010203")
            self.canvas = tk.Canvas(win, bg="#010203", highlightthickness=0)
            self.canvas.pack(fill="both", expand=True)
            win.update_idletasks()
            user = ctypes.windll.user32
            user.GetParent.restype = wintypes.HWND
            hwnd = wintypes.HWND(user.GetParent(wintypes.HWND(win.winfo_id())))
            # Layered, click-through, no activation.
            user.SetWindowLongW(hwnd, -20, user.GetWindowLongW(hwnd, -20) | 0x08080020)
        x0, y0, width, height = area
        self.overlay.geometry(f"{width}x{height}+{x0}+{y0}")
        self.canvas.delete("all")
        if self.banner:
            text = self.canvas.create_text(width//2, 84, text=self.banner, fill="#ffea87",
                                           font=("Microsoft YaHei UI", 17, "bold"))
            a, b, c, d = self.canvas.bbox(text)
            bg = self.canvas.create_rectangle(a-16, b-8, c+16, d+8, fill="#142a39", outline="#ffbd44")
            self.canvas.tag_lower(bg, text)
        for i, (x, y, w, h) in enumerate(hits):
            rect = bounds((x, y, w, h), names[i] if names else "", (width, height))
            if names and names[i]:
                above = y + h + 34 > height
                self.canvas.create_text(min(x, max(0, width-180)), max(26, rect[1]-5) if above else y+h+7,
                                        text=names[i], anchor="sw" if above else "nw",
                                        fill="#ff3545", font=("Microsoft YaHei UI", 11, "bold"))
            if pulses and pulses[i]:
                self.canvas.create_rectangle(*rect, outline="white", width=7)
            self.canvas.create_rectangle(*rect, outline="#ff3545", width=3)
        if not self.overlay.winfo_ismapped():
            self.overlay.deiconify()

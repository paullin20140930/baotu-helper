"""Observe visible chat and foreground scenes in the bound game window. Never inject input."""
import ctypes
from ctypes import wintypes
import os
from math import ceil
from pathlib import Path
from queue import Empty, Queue
import sys
from threading import Event, Thread
from time import monotonic, strftime
import tkinter as tk
from .dialogs import filedialog

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageTk

from .desktop import BG, JADE, MUTED, button, label
from .notice import CHAT_INTERVAL, ChatWorker, Notices, chat_area, chat_frames, phrase_filter
from .markers import Markers, bounds
from .ocr import create_engine
from .tiandi import Tiandi
from .yacha import Alerts, Detector
from .yacha_status import StatusKeys, edit_status


def foreground():
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = wintypes.HWND
    hwnd = user.GetForegroundWindow()
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return hwnd, pid.value


def region(target):
    return chat_region(target) if foreground() == target else None


def game_target(target):
    """A valid, foreground 梦幻西游 client; HWND alone is insufficient."""
    from .game import TITLE, caption
    return bool(target and target[1] not in (0, os.getpid()) and region(target)
                and TITLE.match(caption(target[0])))


def chat_region(target):
    """Use the bound client even without focus, but never a recycled HWND."""
    user = ctypes.windll.user32
    hwnd = wintypes.HWND(target[0])
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    if not pid.value or pid.value != target[1] or not user.IsWindowVisible(hwnd):
        return None
    rect, origin = wintypes.RECT(), wintypes.POINT()
    if not user.GetClientRect(hwnd, ctypes.byref(rect)) or not user.ClientToScreen(hwnd, ctypes.byref(origin)):
        return None
    if rect.right < 100 or rect.bottom < 100 or user.IsIconic(hwnd):
        return None
    return origin.x, origin.y, rect.right, rect.bottom


class SceneWindow:
    """Wake the preloaded detector directly, without waiting for Tk."""
    def __init__(self):
        self.wake = Event()
        self.until = 0

    def trigger(self):
        self.until = monotonic() + 300
        self.wake.set()

    def remaining(self):
        return max(0, ceil(self.until - monotonic()))

    def wait(self, stop, events):
        self.wake.clear()
        if not self.remaining() and not stop.is_set():
            events.put(("standby",))
            self.wake.wait()


def watch_chat(stop, events, target, scene):
    notices = None

    def process(rgb, captured):
        nonlocal notices
        if notices is None:
            notices = Notices(create_engine(threads=1))
        maps = notices.update(rgb, captured)
        if maps and not stop.is_set():
            scene.trigger()
            events.put(("notice", maps))

    worker = ChatWorker(stop, process, .15, phrase_filter())
    try:
        import mss
        with mss.mss() as screen:
            while not stop.is_set():
                started = monotonic()
                worker.check()
                area = chat_region(target)
                if area:
                    rgb = chat_frames.grab(screen, target, chat_area(area))
                    if chat_region(target) == area:
                        worker.submit(rgb, monotonic())
                stop.wait(max(.005, CHAT_INTERVAL - (monotonic() - started)))
    except Exception as exc:
        events.put(("chat_error", str(exc)))
    finally:
        worker.close()


def scene_pause(mode, elapsed):
    if mode == "梦魇夜叉":
        # At most ~6.7 scans/s; even a slow inference must yield to the game.
        return max(.06, .15-elapsed, elapsed*.5)
    return max(0, .04-elapsed)


def observe(stop, events, target, path, mode, filters=(), chat=False, scene=None):
    try:
        detector = Tiandi(*filters) if mode == "天地" else Detector(create_engine(threads=1))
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
                if scene and not scene.remaining():
                    scene.wait(stop, events)
                    if stop.is_set():
                        return
                elif not events.empty():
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
                rgb = cv2.cvtColor(np.asarray(grab), cv2.COLOR_BGRA2RGB)
                # Real-time OCR rotates over at most two new labels per scan.
                # Screenshot tests remain exhaustive (limit=None above).
                hits = detector.detect(rgb, limit=2) if mode == "梦魇夜叉" else detector.detect(rgb)
                elapsed = monotonic() - start
                events.put(("frame", area, hits, elapsed, getattr(detector, "names", [])))
                stop.wait(scene_pause(mode, elapsed))
    except Exception as exc:
        events.put(("error", str(exc)))


class Yacha:
    mode = "梦魇夜叉"
    scene = manual = keys = bind_timer = monitor_control = None

    def __init__(self, frame, mode="梦魇夜叉", spawns=None, monitor_control=None):
        self.spawns = spawns
        self.monitor_control = monitor_control
        self.mode = mode
        self.frame = frame
        self.timer = self.stop_event = self.overlay = None
        self.target = None
        self.notice_until = 0
        self.notice_text = ""
        bar = tk.Frame(frame, bg=BG)
        bar.pack(fill="x", padx=22, pady=16)
        self.start = button(bar, "开始监控", self.toggle)
        self.start.pack(side="left")
        self.file = button(bar, "测试截图", self.test_image, "secondary")
        self.file.pack(side="left", padx=10)
        self.sound = tk.BooleanVar(value=True)
        tk.Checkbutton(bar, text="发现时响铃", variable=self.sound, bg=BG).pack(side="left")
        button(bar, "试听", self.play_sound, "secondary").pack(side="left", padx=6)
        self.audio_status = label(bar, "", 10, MUTED)
        self.audio_status.pack(side="left")
        self.history = []
        self.chat = tk.BooleanVar(value=mode == "梦魇夜叉")
        self.options = []
        if mode == "梦魇夜叉":
            option = tk.Checkbutton(bar, text="夜叉公告提醒", variable=self.chat, bg=BG)
            option.pack(side="left")
            self.options.append(option)
            row = tk.Frame(frame, bg=BG)
            row.pack(anchor="w", padx=22)
            self.keys = StatusKeys(foreground, (lambda: self.monitor_control.chord)
                                   if self.monitor_control else None)
            self.manual = button(row, "手动开启画面检测（5 分钟）", self.start_scene)
            self.manual.pack(side="left")
            self.bind_button = button(row, "仅绑定状态", self.bind_status, "secondary")
            self.bind_button.pack(side="left", padx=8)
            button(row, "状态快捷键", lambda: edit_status(frame, self.keys), "secondary").pack(side="left")
            self.key_hint = label(frame, "", 10, MUTED)
            self.key_hint.pack(anchor="w", padx=22, pady=(6, 0))
            option.configure(command=self.sync_manual)
            self.recent = label(frame, "公告记录 · 暂无", 10, JADE)
            self.recent.pack(anchor="w", padx=22, pady=4)
        if mode == "天地":
            filters = tk.Frame(frame, bg=BG)
            filters.pack(fill="x", padx=22, pady=(0, 10))
            self.options = self.spawns.controls(filters)
            self.start.configure(text="开始场景监控")
            label(frame, "场景监控沿用首页的星宿设置。星宿和妖王公告可在首页开关。", 10, MUTED).pack(anchor="w", padx=22)
        if self.monitor_control:
            shortcut_row = tk.Frame(frame, bg=BG)
            shortcut_row.pack(fill="x", padx=22, pady=(0, 6))
            self.monitor_hint = label(shortcut_row, "", 10, MUTED, wraplength=570, justify="left")
            self.monitor_hint.pack(side="left")
            button(shortcut_row, "监控快捷键", lambda: self.monitor_control.edit(frame),
                   "secondary").pack(side="right")
            self.monitor_control.refresh_hint(self)
        self.status = label(frame, "", 12, JADE, "bold")
        self.status.pack(anchor="w", padx=22)
        if mode == "梦魇夜叉":
            hint = ("公告 · 调宽聊天栏，尽量让「夜叉跑到了」和红色地点在同一行。切走后也要保持聊天栏可见。\n"
                    "找怪 · 开始后 3 秒内切回目标窗口，找怪时保持前台。勾选公告提醒后，仅新公告自动开启 5 分钟检测。\n"
                    "漏报时可点「手动开启画面检测」。如需持续找怪，停止监控后取消勾选「夜叉公告提醒」再启动。")
        else:
            hint = ("公告 · 保持游戏在前台，左侧聊天栏要能看到红色「系统」标记和完整公告。开启前已有的公告不响铃。\n"
                    "找怪 · 勾选地煞只会自动开启公告。找怪还需点「开始场景监控」，3 秒内切回目标窗口，切走即暂停。")
        guide = label(frame, hint, 10, MUTED, justify="left", anchor="w", wraplength=620)
        guide.pack(fill="x", padx=22, pady=6)
        guide.bind("<Configure>", lambda event: guide.configure(wraplength=max(1, event.width - 6)))
        self.preview = label(frame, "", 14, MUTED)
        self.preview.pack(expand=True, fill="both", padx=22, pady=12)
        self.shutdown()

    def bind_status(self):
        if self.keys.target:
            self.reset_status()
        elif self.target:
            self.attach_status(self.target)
        elif sys.platform == "win32":
            self.bind_button.configure(state="disabled")
            self.key_hint.configure(text="请在 3 秒内切回要绑定的游戏窗口")
            self.bind_timer = self.frame.after(3000, lambda: self.attach_status(foreground()))
        else:
            self.key_hint.configure(text="状态快捷键需要 Windows")

    def attach_status(self, target, *, register_monitor=True):
        from .game import TITLE, caption
        self.bind_timer = None
        self.bind_button.configure(state="normal")
        if not TITLE.match(caption(target[0])) or not chat_region(target):
            self.keys.stop()
            self.bind_button.configure(text="仅绑定状态")
            self.key_hint.configure(text="未绑定状态，请切回梦幻西游游戏窗口后重试")
            return
        try:
            self.keys.bind(target)
        except Exception as exc:
            self.reset_status()
            self.key_hint.configure(text=f"状态快捷键未启动：{exc}")
            return
        self.bind_button.configure(text="停止状态切换")
        self.key_hint.configure(text=f"状态绑定窗口 {target[0]} · 仅在该窗口处于前台时响应")
        if register_monitor and self.monitor_control:
            self.monitor_control.bind(self, target)

    def reset_status(self):
        if self.bind_timer is not None:
            self.frame.after_cancel(self.bind_timer)
            self.bind_timer = None
        self.keys.stop()
        self.bind_button.configure(text="仅绑定状态", state="normal")
        self.key_hint.configure(text="仅绑定状态无需开启监控。按键和显示文字可在「状态快捷键」中设置。")

    def leave(self):
        # Keep live monitoring and independent status bindings across navigation.
        if self.stop_event is not None or (self.keys and
                (self.keys.target or self.bind_timer is not None)):
            return True
        # A static screenshot preview/overlay is not a live monitor.
        return self.shutdown()

    def shutdown(self):
        if self.keys:
            self.reset_status()
        return self.stop_monitor()

    def stop_monitor(self):
        if self.timer is not None:
            self.frame.after_cancel(self.timer)
        if self.stop_event:
            self.stop_event.set()
            if self.scene:
                self.scene.wake.set()
        self.scene = None
        if self.keys and self.bind_timer is None:
            self.bind_button.configure(state="normal")
        self.sync_manual()
        if self.overlay:
            self.overlay.destroy()
        self.timer = self.stop_event = self.overlay = self.target = None
        self.notice_until = 0
        self.clear_marks()
        self.start.configure(text="开始场景监控" if self.mode == "天地" else "开始监控")
        self.file.configure(state="normal")
        for option in getattr(self, "options", ()):
            option.configure(state="normal")
        self.preview.configure(image="", text=f"{self.mode} · 发现时标出名字的位置，请手动操作。")
        self.preview.image = None
        self.status.configure(text="场景监控未开启" if self.mode == "天地" else "未监控 · 可先测试一张游戏截图")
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

    def toggle(self, bound_target=None):
        if bound_target is not None:
            # A screenshot test or another window's pending/manual run is not
            # a live monitor for this shortcut.
            if not game_target(bound_target) or (self.stop_event and self.target != bound_target):
                return
        if self.stop_event:
            live = self.target is not None
            self.stop_monitor()
            if live and self.spawns:
                self.spawns.suspend()
        elif sys.platform == "win32":
            # Reuse the same start logic/settings; only the already-verified
            # bound window can skip the manual 3-second selection.
            self.begin(None, bound_target=bound_target)
        else:
            self.status.configure(text="实时监控需要 Windows，可使用测试截图。")

    def test_image(self):
        path = filedialog.askopenfilename(filetypes=[("游戏截图", "*.png *.jpg *.jpeg *.bmp *.webp")])
        if path:
            self.begin(path)

    def sync_manual(self):
        if self.manual:
            self.manual.configure(state="normal" if self.chat.get() else "disabled")

    def start_scene(self):
        if self.scene:
            self.scene.trigger()
            self.status.configure(text="已开启画面检测 5 分钟，请切回游戏")
        elif not self.stop_event:
            self.toggle()
            if self.scene:
                self.scene.trigger()

    def begin(self, path, bound_target=None, restoring=False):
        if self.keys and not path:
            if self.bind_timer is not None:
                self.reset_status()
            self.bind_button.configure(state="disabled")
        self.filters = ()
        if self.mode == "天地":
            self.filters = self.spawns.scene_filters()
            if not any(self.filters):
                self.status.configure(text="请勾选天罡、地煞，或在首页开启星宿。妖王只提供公告提醒。")
                return
            for option in self.options:
                option.configure(state="disabled")
        if self.manual:
            self.options[0].configure(state="disabled")
            self.scene = SceneWindow() if self.chat.get() and not path else None
            self.manual.configure(state="normal" if self.scene else "disabled")
        self.stop_event = Event()
        self.events = Queue()
        self.alerts = Alerts()
        self.file.configure(state="disabled")
        self.start.configure(text="停止场景监控" if self.mode == "天地" else "停止")
        self.preview.configure(image="", text="等待识别…")
        self.preview.image = None
        self.countdown(0 if path or bound_target is not None else 3, path, bound_target, restoring)

    def countdown(self, seconds, path, bound_target=None, restoring=False):
        self.timer = None
        if seconds:
            self.status.configure(text=f"{seconds} 秒后绑定前台窗口，请切回游戏")
            self.timer = self.frame.after(1000, self.countdown, seconds-1, path, bound_target, restoring)
            return
        if not path:
            self.target = bound_target if bound_target is not None else foreground()
            if self.keys:
                self.bind_button.configure(state="normal")
            if not (chat_region(self.target) if restoring else game_target(self.target)):
                self.stop_monitor()
                self.status.configure(text="没有选中梦幻西游游戏窗口，请重新开始并切回游戏。")
                return
            if self.keys:
                self.attach_status(self.target, register_monitor=False)
            if self.monitor_control:
                self.monitor_control.bind(self, self.target)
            if self.spawns and not restoring:
                self.spawns.resume()
        self.status.configure(text="正在加载本地识别模型…")
        if self.chat.get() and not path:
            Thread(target=watch_chat, args=(self.stop_event, self.events, self.target, self.scene), daemon=True).start()
        Thread(target=observe, args=(self.stop_event, self.events, self.target, path,
                                     self.mode, self.filters, self.chat.get(), self.scene), daemon=True).start()
        self.poll()

    def record_notice(self, maps, live):
        stamp = strftime("%H:%M:%S") if live else "截图"
        self.history = ([f"{stamp} {name}" for name in reversed(maps)] + self.history)[:3]
        self.recent.configure(text="夜叉公告 · " + "    |    ".join(self.history))
        if live:
            self.notice_until = monotonic() + 30
            self.notice_text = stamp[:5] + "  " + "、".join(dict.fromkeys(maps))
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
                self.stop_monitor()
                self.status.configure(text="识别失败：" + event[1])
                return
            if event[0] == "image":
                self.stop_monitor()
                self.show_image(*event[1:4])
                if len(event) > 4 and event[4]:
                    self.record_notice(event[4], False)
                else:
                    self.notify(event[2])
                return
            if event[0] == "standby":
                self.clear_marks()
                self.status.configure(text="待机 · 仅监控夜叉公告")
                self.preview.configure(text="新公告会自动开启 5 分钟画面检测，也可手动开启。")
            elif event[0] == "notice":
                self.area = region(self.target)
                self.record_notice(event[1], True)
            elif event[0] == "chat_error":
                self.recent.configure(text="公告监控失败：" + event[1])
            elif event[0] == "idle" or region(self.target) != event[1]:
                self.clear_marks()
                self.status.configure(text="场景检测暂停 · 切回绑定窗口后自动继续")
            else:
                _, area, hits, elapsed, names = event
                self.area = area
                self.markers.update(hits, names, monotonic())
                scene = self.scene
                state = f"画面检测剩余 {scene.remaining()} 秒" if scene else "监控中"
                self.status.configure(text=f"{state} · {self.describe_hits(hits, names)} · 截取及识别 {elapsed*1000:.0f} ms")
                self.preview.configure(text="已在游戏中标记名牌" if hits else f"正在寻找{self.mode}…")
                self.notify(hits)
        if self.area:
            visible = self.markers.visible(monotonic())
            if visible != self.drawn:
                self.drawn = visible
                self.mark(self.area, [v[0] for v in visible], [v[1] for v in visible],
                          [v[2] for v in visible])
        self.timer = self.frame.after(30 if self.mode == "梦魇夜叉" else 15, self.poll)

    def clear_marks(self):
        self.area = None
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
        if not hits:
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

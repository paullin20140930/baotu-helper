"""Application-wide system notices, independent of the active tool page."""
from datetime import datetime
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import ttk
from .alert_sound import AlertSound
from .dialogs import messagebox

from .spawns import DISHA, KING, STAR, Reader, enabled_at


def watch(stop, out, kinds):
    import mss
    from .game import TITLE, caption
    from .notice import CHAT_INTERVAL, ChatWorker, chat_area, chat_frames, phrase_filter, star_filter
    from .ocr import create_engine
    from .yacha_desktop import foreground, region

    previous = None
    def status(value):
        nonlocal previous
        if previous != value:
            previous = value
            out.put((value, None))

    reader = None

    def process(rgb, when, captured):
        nonlocal reader
        if reader is None:
            reader = Reader(create_engine(threads=1))
        for event in reader.update(rgb, kinds, when, captured):
            if not stop.is_set():
                out.put((when.strftime("%H:%M:%S"), event))

    candidate = (phrase_filter(disha=True) if DISHA in kinds else
                 star_filter() if STAR in kinds else lambda rgb: False)
    worker = ChatWorker(stop, process, .25, candidate)
    try:
        with mss.mss() as screen:
            delay = 0
            while not stop.wait(delay):
                started = monotonic()
                delay = .25
                worker.check()
                when = datetime.now()
                if not enabled_at(kinds, when):
                    status("等待整点")
                    continue
                target = foreground()
                area = region(target) if target[0] and TITLE.match(caption(target[0])) else None
                if not area:
                    status("等待游戏前台")
                    continue
                box = chat_area(area)
                if foreground() != target:
                    continue
                rgb = chat_frames.grab(screen, target, box)
                if foreground() != target:
                    continue
                status("监控中")
                worker.submit(rgb, when, monotonic())
                delay = max(.005, (CHAT_INTERVAL if DISHA in kinds else .25) - (monotonic() - started))
    except Exception as error:
        out.put(("监控停止 · " + str(error), None))
    finally:
        worker.close()


SKY = "天罡"
OPTIONS = ((SKY, "天罡 · 仅场景"), (DISHA, "地煞"), (STAR, "星宿"), (KING, "妖王 · 仅公告"))
SCENE_KINDS = (SKY, DISHA, STAR)
NOTICE_KINDS = (DISHA, STAR, KING)


class SpawnAlerts:
    def __init__(self, root, parent, alert_sound=None):
        self.root = root
        self.alert_sound = alert_sound or AlertSound(root)
        self.stop = Event()
        self.suspended = False
        self.history = []
        self.latest = {}
        self.flags = {kind: tk.BooleanVar(root, value=kind == STAR) for kind, _ in OPTIONS}
        self.star_chosen = False
        self.status = tk.StringVar(root, "公告未开启")
        row = tk.Frame(parent, bg=parent.cget("bg"))
        row.pack(side="bottom", fill="x", pady=3)
        self.controls(row, home=True)

    def controls(self, row, *, home=False):
        """Only home exposes the global star and demon king switches."""
        bg = row.cget("bg")
        tk.Label(row, text="天地提醒", bg=bg).pack(side="left")
        buttons = []
        for kind, title in OPTIONS:
            if not home and kind in (STAR, KING):
                continue
            option = tk.Checkbutton(row, text=title, bg=bg, variable=self.flags[kind],
                                    command=(lambda k=kind: self.user_changed(k))
                                    if kind in NOTICE_KINDS else None)
            option.pack(side="left", padx=3)
            if kind in SCENE_KINDS:
                buttons.append(option)
        ttk.Button(row, text="公告记录", command=self.show_history).pack(side="right")
        if home:
            self.alert_sound.widgets(row, bg).pack(side="right", padx=(0, 8))
        tk.Label(row, textvariable=self.status, bg=bg).pack(side="left")
        return buttons

    def star_preference(self):
        """Persist the star default only after the player changes it."""
        return self.flags[STAR].get() if self.star_chosen else None

    def restore_star(self, value):
        self.flags[STAR].set(value)
        self.star_chosen = True

    def user_changed(self, kind):
        if kind == STAR:
            self.star_chosen = True
        self.change()

    def scene_filters(self):
        return tuple(self.flags[kind].get() for kind in SCENE_KINDS)

    def close(self):
        self.stop.set()

    def suspend(self):
        """Pause selected announcements without changing saved preferences."""
        if self.suspended or not any(self.flags[k].get() for k in NOTICE_KINDS):
            return
        self.suspended = True
        self.close()
        self.latest.clear()
        self.status.set("公告已暂停 · 保留勾选")

    def resume(self):
        if self.suspended:
            self.suspended = False
            self.change()

    def change(self):
        self.close()
        kinds = {k for k in NOTICE_KINDS if self.flags[k].get()}
        self.latest = {k: v for k, v in self.latest.items() if k in kinds}
        if self.suspended:
            self.status.set("公告已暂停 · 保留勾选")
            return
        self.status.set("公告准备中" if kinds else "公告未开启")
        if kinds:
            self.stop = Event()
            out = Queue()
            Thread(target=watch, args=(self.stop, out, kinds), daemon=True).start()
            self.poll(self.stop, out)

    def poll(self, stop, out):
        if stop.is_set():
            return
        while True:
            try:
                stamp, event = out.get_nowait()
            except Empty:
                break
            if event is None:
                self.status.set("公告 · " + stamp)
                if stamp.startswith("监控停止"):
                    stop.set()
                    return
                continue
            kind, maps = event
            line = kind + " · " + "、".join(maps)
            self.history = [stamp + "  " + line] + self.history[:19]
            self.latest[kind] = (monotonic() + (300 if kind in (STAR, DISHA) else 60), line)
            self.alert_sound.play(self.root.bell)
        self.root.after(150, self.poll, stop, out)

    def display(self):
        return "\n".join(line for until, line in self.latest.values() if monotonic() < until)

    def show_history(self):
        messagebox.showinfo("最近 20 条公告", "\n".join(self.history) or "暂无新公告。勾选地煞、星宿或妖王后，请保持游戏系统消息可见。\n只记录本次启动后新识别的公告，星宿在整点前后 2 分钟内识别。", parent=self.root)

"""Application-wide system notices, independent of the active tool page."""
from datetime import datetime
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic
import tkinter as tk
from tkinter import messagebox, ttk

from .spawns import DISHA, KING, STAR, Reader, enabled_at


def watch(stop, out, kinds):
    import cv2
    import numpy as np
    import mss
    from .game import TITLE, caption
    from .notice import chat_area
    from .ocr import create_engine
    from .yacha_desktop import foreground, region

    previous = None
    def status(value):
        nonlocal previous
        if previous != value:
            previous = value
            out.put((value, None))

    try:
        reader = None
        with mss.mss() as screen:
            while not stop.wait(.25):
                when = datetime.now()
                if not enabled_at(kinds, when) and not (when.minute == 59 and when.second >= 50):
                    status("等待整点")
                    continue
                target = foreground()
                area = region(target) if target[0] and TITLE.match(caption(target[0])) else None
                if not area:
                    status("等待游戏前台")
                    continue
                if reader is None:
                    status("正在准备识别")
                    reader = Reader(create_engine())
                x, y, w, h = chat_area(area)
                if foreground() != target:
                    continue
                shot = screen.grab(dict(left=x, top=y, width=w, height=h))
                if foreground() != target:
                    continue
                status("监控中")
                rgb = cv2.cvtColor(np.asarray(shot), cv2.COLOR_BGRA2RGB)
                for event in reader.update(rgb, kinds, datetime.now(), monotonic()):
                    out.put((when.strftime("%H:%M:%S"), event))
    except Exception as error:
        out.put(("监控停止 · " + str(error), None))


class SpawnAlerts:
    def __init__(self, root, parent):
        self.root = root
        self.stop = Event()
        self.history = []
        self.latest = {}
        self.flags = {}
        row = tk.Frame(parent, bg=parent.cget("bg"))
        row.pack(side="bottom", fill="x", pady=3)
        tk.Label(row, text="跨页公告提醒", bg=row.cget("bg")).pack(side="left")
        for kind, title in [(STAR, "星宿 · 整点"), (DISHA, "地煞"), (KING, "妖王 · 全天")]:
            self.flags[kind] = tk.BooleanVar(root)
            tk.Checkbutton(row, text=title, bg=row.cget("bg"), variable=self.flags[kind],
                           command=self.change).pack(side="left", padx=5)
        ttk.Button(row, text="公告记录", command=self.show_history).pack(side="right")
        self.status = tk.StringVar(root, "未开启")
        tk.Label(row, textvariable=self.status, bg=row.cget("bg")).pack(side="left")

    def close(self):
        self.stop.set()

    def change(self):
        self.close()
        kinds = {k for k, flag in self.flags.items() if flag.get()}
        self.latest = {k: v for k, v in self.latest.items() if k in kinds}
        self.status.set("准备中" if kinds else "未开启")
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
                self.status.set(stamp)
                if stamp.startswith("监控停止"):
                    stop.set()
                    for flag in self.flags.values():
                        flag.set(False)
                    return
                continue
            kind, maps = event
            line = kind + " · " + "、".join(maps)
            self.history = [stamp + "  " + line] + self.history[:19]
            self.latest[kind] = (monotonic() + (300 if kind in (STAR, DISHA) else 60), line)
            try:
                import winsound
                winsound.PlaySound(str(Path(__file__).with_name("alert.wav")),
                                   winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            except (ImportError, RuntimeError):
                self.root.bell()
        self.root.after(150, self.poll, stop, out)

    def display(self):
        return "\n".join(line for until, line in self.latest.values() if monotonic() < until)

    def show_history(self):
        messagebox.showinfo("最近 20 条公告", "\n".join(self.history) or "暂无刷新记录", parent=self.root)

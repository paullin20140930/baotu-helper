"""Treasure map panel. Hook callbacks enqueue work and never access Tk."""
import queue
import threading
import tkinter as tk
from tkinter import ttk
from ..dialogs import messagebox

from ..scan_key import GAME_ALT_KEYS, TypingGuard, is_scan_key
from ..desktop import BG, INK, JADE, MUTED, button, label
from .locations import GOLDEN_LOCATIONS
from .scanner import BaotuScanner


def physical_key(message, data, guard=None):
    # Windows low-level keyboard hook: ignore injected keys and Alt combinations.
    # In particular the battle macro sends Alt+Q, which must not end a scan.
    if (guard and message in (0x100, 0x104) and data.flags & 0x20
            and not data.flags & 0x10 and data.vkCode in GAME_ALT_KEYS):
        guard.function_pressed()
    return not (data.flags & (0x10 | 0x20))


def command_for(key, keyboard, hotkeys_running=False):
    if key == keyboard.Key.space:
        return "skip"
    if key == keyboard.Key.esc:
        return None if hotkeys_running else "finish"
    if is_scan_key(key):
        return "scan"
    return {"u": "undo", "e": "edit", "n": "next",
            "p": "summary", "q": "finish"}.get((getattr(key, "char", None) or "").lower())


class Treasure:
    def __init__(self, frame, hotkeys_running):
        self.hotkeys_running = hotkeys_running
        self.frame = frame
        self.scanner = self.listener = None
        self.events = queue.Queue()
        self.busy = self.editing = False
        self.finished = self.finish_pending = False
        self.generation = 0
        top = tk.Frame(frame, bg=BG)
        top.pack(fill="x", padx=20, pady=14)
        self.position = label(top, "第 1 包   ·   第 1 行，第 1 列", 15, INK, "bold")
        self.position.pack(side="left")
        self.start_button = button(top, "开始扫描", self.start)
        self.start_button.pack(side="right")
        self.finish_button = button(top, "结束并生成清单", self.finish, "secondary")
        self.finish_button.pack(side="right", padx=10)
        self.status = label(frame, "点击开始后，切回游戏，将鼠标悬停在宝图上，开启 Caps Lock 后单按 S。", 11, JADE)
        self.status.pack(anchor="w", padx=20)
        label(frame, "大写锁定时单按 S 扫描    空格 跳过    U 撤销    E 修订    N 换包    P 查看分组    Q 结束（快捷键运行时 Esc 仅切换快捷键）",
              10, MUTED).pack(anchor="w", padx=20, pady=10)
        controls = tk.Frame(frame, bg=BG)
        controls.pack(side="bottom", fill="x", padx=20, pady=12)
        for title, cmd in [("跳过", "skip"), ("撤销", "undo"), ("修订上一张", "edit"), ("下一包", "next")]:
            button(controls, title, lambda c=cmd: self.act(c), "secondary").pack(side="left", padx=3)
        self.count = label(controls, "已记录 0 张", 11, INK, "bold")
        self.count.pack(side="right")
        area = tk.Frame(frame, bg="white")
        area.pack(fill="both", expand=True, padx=20)
        self.table = ttk.Treeview(area, columns=("map", "count", "pos"), show="headings")
        for col, title, width in [("map", "地图", 150), ("count", "张数", 70), ("pos", "位置（行，列，包裹）", 520)]:
            self.table.heading(col, text=title, anchor="w")
            self.table.column(col, width=width, anchor="w")
        for axis, orientation, side in [("y", "vertical", "right"), ("x", "horizontal", "bottom")]:
            bar = ttk.Scrollbar(area, orient=orientation, command=getattr(self.table, axis + "view"))
            bar.pack(side=side, fill=axis)
            self.table.configure(**{axis + "scrollcommand": bar.set})
        self.table.pack(fill="both", expand=True)
        frame.after(60, self.poll)

    def start(self):
        if self.busy or self.editing:
            return
        if self.listener:
            self.pause()
            return
        if self.scanner is None or self.finished:
            if self.finished and not messagebox.askyesno("新一轮扫描", "清空当前分组并开始新一轮？已保存的 JSON 会保留。"):
                return
            self.worker(BaotuScanner, "init")
        else:
            self.listen()

    def listen(self):
        self.generation += 1
        generation = self.generation
        keyboard = self.scanner.keyboard
        held = set()
        guard = TypingGuard()

        def press(key):
            cmd = command_for(key, keyboard, self.hotkeys_running())
            if cmd in held:
                return
            blocked = guard.press(key, keyboard, cmd)
            if cmd:
                held.add(cmd)
                if not blocked and not self.editing and (not self.busy or cmd == "finish"):
                    self.events.put(("key", generation, cmd))

        def release(key):
            # Caps Lock may have changed since the key went down.
            if getattr(key, "vk", None) == ord("S") or getattr(key, "char", None) in ("s", "S"):
                held.discard("scan")
            else:
                held.discard(command_for(key, keyboard, self.hotkeys_running()))

        self.listener = keyboard.Listener(on_press=press, on_release=release,
                                          win32_event_filter=lambda msg, data: physical_key(msg, data, guard))
        self.listener.start()
        self.start_button.configure(text="暂停扫描")
        self.status.configure(text="正在监听游戏按键，等待扫描…")

    def pause(self):
        self.generation += 1
        if self.listener:
            self.listener.stop()
            self.listener = None
        self.start_button.configure(text="继续扫描")
        self.status.configure(text="已暂停按键监听，当前记录已保留。")

    def worker(self, func, event):
        self.busy = True
        self.status.configure(text="正在加载识别引擎…" if event == "init" else "正在识别宝图…")

        def run():
            try:
                result = func()
                self.events.put((event, None, result))
            except Exception as exc:
                self.events.put(("error", None, str(exc)))
        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        try:
            while not self.events.empty():
                event, generation, value = self.events.get_nowait()
                if event == "key":
                    if generation == self.generation:
                        self.act(value)
                    continue
                self.busy = False
                if event == "error":
                    self.finish_pending = False
                    self.pause()
                    messagebox.showerror("打图失败", value)
                    continue
                if event == "init":
                    self.scanner = value
                    self.finished = False
                    self.listen()
                elif event == "scan":
                    if len(self.scanner.records) > self.before:
                        self.status.configure(text="已记录 · " + self.scanner.records[-1]["map"])
                    else:
                        self.status.configure(text="未新增记录，请稍等或移动鼠标后重试。")
                self.refresh()
                if self.finish_pending:
                    self.finish_pending = False
                    self.finish()
        finally:
            self.frame.after(60, self.poll)

    def refresh(self):
        s = self.scanner
        self.position.configure(text=f"第 {s.batch} 包   ·   第 {s.row} 行，第 {s.col} 列")
        self.count.configure(text=f"已记录 {len(s.records)} 张")
        self.table.delete(*self.table.get_children())
        width = 520
        for name, rows in s.get_grouped_maps().items():
            positions = "   ".join(f"({r['row']}, {r['col']}, {r['batch']})" for r in rows)
            width = max(width, 105 * len(rows))
            self.table.insert("", "end", values=(name, len(rows), positions))
        self.table.column("pos", width=width, minwidth=width)

    def act(self, cmd):
        if self.editing or self.finished or not self.scanner:
            return
        if cmd == "finish":
            self.finish()
            return
        if self.busy:
            return
        s = self.scanner
        if cmd == "scan":
            self.before = len(s.records)
            self.worker(s.scan_once, "scan")
            return
        if cmd == "edit":
            if not s.records:
                self.status.configure(text="还没有可修订的记录。")
                return
            self.editing = True
            try:
                win = tk.Toplevel(self.frame)
                win.title("修订上一张宝图")
                box = ttk.Combobox(win, values=GOLDEN_LOCATIONS, state="readonly")
                box.set(s.records[-1]["map"])
                box.pack(padx=24, pady=16)
                def submit():
                    s.edit_last(box.get())
                    win.destroy()
                button(win, "保存修订", submit).pack(pady=(0, 14))
                win.grab_set()
                win.lift()
                win.focus_force()
                win.wait_window()
            finally:
                self.editing = False
        elif cmd == "summary":
            self.frame.winfo_toplevel().deiconify()
            self.frame.winfo_toplevel().lift()
        else:
            {"undo": s.undo_last, "skip": s.skip_slot, "next": s.next_batch}[cmd]()
        self.refresh()

    def finish(self):
        if self.finished or not self.scanner or self.editing:
            return
        if self.busy:
            self.finish_pending = True
            return
        self.pause()
        self.scanner.save_results()
        self.scanner.export_and_open_txt()
        self.finished = True
        self.start_button.configure(text="开始新一轮")
        self.status.configure(text="已保存分组，临时 TXT 在退出助手时清理。" if self.scanner.records else "本轮未记录宝图。")

    def leave(self):
        if self.busy or self.editing:
            self.status.configure(text="请等待当前操作完成后再离开。")
            return False
        if self.listener:
            self.pause()
        return True

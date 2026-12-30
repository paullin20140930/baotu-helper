"""Run from the extracted MHXY directory with its bundled python.exe."""
import subprocess
import wave
import winsound
import time
import tkinter as tk
from tkinter import ttk
from PIL import Image
from pathlib import Path
from mhxy.desktop import Assistant
from mhxy.ocr import create_engine
from mhxy.market.scan import scan
from mhxy.baotu.scanner import BaotuScanner

with wave.open("mhxy/alert.wav", "rb") as sound:
    assert sound.getnframes() > 0 and sound.getsampwidth() == 2

root = tk.Tk()
root.iconbitmap(default=str(Path("windows/assistant.ico").resolve()))
app = Assistant(root)
for name in ("打图", "摆摊", "梦魇夜叉", "天地", "快捷键"):
    app.show(name)
    root.update()
    assert app.pages[name][0].winfo_ismapped()
    if name == "摆摊":
        market = app.pages[name][1]
        market.directory_path = Path("Samples").resolve()
        market.begin_watch()
        assert market.watcher is not None and market.key_timer is not None
        def wait_for(condition):
            deadline = time.monotonic() + 8
            while not condition():
                if time.monotonic() > deadline:
                    raise AssertionError("Floating controls did not synchronize")
                root.update()
                time.sleep(.02)

        wait_for(app.floating.market.winfo_ismapped)
        assert app.floating.window.attributes("-topmost")
        for expected in (False, True):
            row = app.floating.market
            row.event_generate("<ButtonPress-1>", x=10, y=10)
            row.event_generate("<ButtonRelease-1>", x=10, y=10)
            assert bool(market.watcher) == expected
        market.toggle_panel()
        panel = market.panel
        panel.names[0] = "吸血"
        market.result = ([("sell", "吸血", 855555)], [], {})
        market.update_panel()
        root.update()
        assert len(panel.cells) == 20 and panel.window.attributes("-topmost")
        panel.cells[0].event_generate("<Enter>")
        assert "855,555" in panel.detail.cget("text")
        market.toggle_panel()
        assert market.panel is None and market.watcher
        market.result = None
        market.configure()
        root.update()
        for widget in app.pages[name][0].winfo_children():
            if isinstance(widget, tk.Toplevel):
                widget.destroy()
        fields = ("出售", "土属性吸收", "798888")
        dialog = market.dialog("人工核对", ("类型", "名称", "价格"), fields,
                               lambda _: None, quote=True, preview=Image.new("RGB", (159, 53)))
        root.update()
        assert dialog.preview.width() == 398
        entries = [w for w in dialog.winfo_children() if isinstance(w, ttk.Entry)]
        assert tuple(w.get() for w in entries if w.winfo_ismapped()) == fields
        dialog.destroy()
    if name in ("梦魇夜叉", "天地"):
        yacha = app.pages[name][1]
        if name == "梦魇夜叉":
            from mhxy.notice import Notices
            assert Notices(None).phrase.size and yacha.chat.get()
        if name == "天地":
            from mhxy.tiandi import Tiandi
            assert Tiandi().glyphs["di"].shape == (16, 16)
            assert yacha.sky.get() and yacha.earth.get()
        yacha.mark((10, 10, 400, 300), [(120, 100, 60, 16)])
        root.update()
        assert yacha.overlay.winfo_ismapped()
    app.show("首页")
    if name in ("梦魇夜叉", "天地"):
        assert yacha.overlay is None
    root.update()
    if name == "摆摊":
        assert not market.active and market.key_timer is None and market.watch_timer is None
root.destroy()
engine = create_engine()
for pattern, expected in [
    ("test_img1*", ("sell", "否定信仰", 498888)),
    ("test_img4*", ("buy", "连击", 500000)),
]:
    sample = next(Path("Samples").glob(pattern))
    rows, issues = scan(sample, engine)
    print(f"{sample.name}: {len(rows)} quotes, {len(issues)} warnings", flush=True)
    if expected not in rows:
        raise AssertionError(ascii((sample.name, expected, rows[:3], issues[:3])))
import mss
from pynput import keyboard, mouse
subprocess.run(["hotkeys/AutoHotkey64.exe", "/ErrorStdOut", "hotkeys/SuiteHotkeys.ahk",
                "--self-test"], timeout=25, check=True)

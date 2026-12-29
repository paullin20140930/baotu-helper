"""Run from the extracted MHXY directory with its bundled python.exe."""
import subprocess
import tkinter as tk
from pathlib import Path
from mhxy.desktop import Assistant
from mhxy.ocr import create_engine
from mhxy.market.scan import scan
from mhxy.baotu.scanner import BaotuScanner

root = tk.Tk()
root.iconbitmap(default=str(Path("windows/assistant.ico").resolve()))
app = Assistant(root)
for name in ("打图", "摆摊", "快捷键"):
    app.show(name)
    root.update()
    assert app.pages[name][0].winfo_ismapped()
    if name == "摆摊":
        app.pages[name][1].configure()
        root.update()
        for widget in app.pages[name][0].winfo_children():
            if isinstance(widget, tk.Toplevel):
                widget.destroy()
    app.show("首页")
    root.update()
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

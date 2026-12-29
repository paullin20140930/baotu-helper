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
assert scan(next(Path("Samples").glob("test_img1*")), engine)[0]
import mss
from pynput import keyboard, mouse
subprocess.run(["hotkeys/AutoHotkey64.exe", "/ErrorStdOut", "hotkeys/SuiteHotkeys.ahk",
                "--self-test"], timeout=25, check=True)

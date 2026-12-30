import ctypes
import os
from pathlib import Path
import sys
import traceback

base = Path(__file__).resolve().parent
os.chdir(base)
update_work = os.environ.pop("MHXY_UPDATE_WORK", "")
if sys.platform == "win32":
    retried = len(sys.argv) == 3 and sys.argv[1] == "--resume-update"
    if retried:
        update_work = sys.argv[2]
    if update_work:
        from mhxy.update import ensure_admin
        try:
            if not ensure_admin(base, Path(update_work), retried):
                sys.exit(0)
        except Exception:
            # The detached installer detects failure and rolls the files back.
            sys.exit(1)
    ctypes.windll.user32.SetProcessDPIAware()
    ctypes.windll.kernel32.CreateMutexW.restype = ctypes.c_void_p
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\MHXY-Assistant-Desktop")
    if ctypes.windll.kernel32.GetLastError() == 183:
        ctypes.windll.user32.MessageBoxW(None, "梦幻助手已经打开，请从任务栏切换。", "梦幻助手", 64)
        sys.exit(0)
if sys.stdout is None:
    sys.stdout = sys.stderr = open(os.devnull, "w")
try:
    import tkinter as tk
    from mhxy.desktop import Assistant
    root = tk.Tk()
    if sys.platform == "win32":
        root.iconbitmap(default=str(base / "windows" / "assistant.ico"))
    root.report_callback_exception = lambda *args: tk.messagebox.showerror("操作失败", "".join(traceback.format_exception(*args)))
    app = Assistant(root)
    if update_work:
        from mhxy.update import confirm_start
        def finish_update():
            mode = confirm_start(base, Path(update_work))
            if mode:
                app.restore_hotkeys(mode)
        root.after_idle(finish_update)
    elif app.updates.enabled:
        root.after(1500, app.updates.check)
    root.mainloop()
except Exception:
    if update_work:
        sys.exit(1)
    if sys.platform == "win32":
        ctypes.windll.user32.MessageBoxW(None, traceback.format_exc(), "梦幻助手启动失败", 16)
    else:
        raise

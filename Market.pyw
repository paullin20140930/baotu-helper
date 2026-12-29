import sys
import tkinter as tk
from tkinter import messagebox
import traceback

if sys.platform == "win32":
    import ctypes
    ctypes.windll.user32.SetProcessDPIAware()

root = tk.Tk()
root.withdraw()
try:
    from mhxy.market.desktop import Market
    app = Market(root)
    root.deiconify()
    root.mainloop()
except Exception:
    messagebox.showerror("摆摊助手启动失败", traceback.format_exc(), parent=root)

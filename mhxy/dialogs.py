"""Position helper dialogs relative to the main Tk window."""
import ctypes
from ctypes import wintypes
from functools import wraps
import sys
import tkinter as tk
from tkinter import filedialog, messagebox

from types import SimpleNamespace


def centered(x, y, width, height, w, h):
    return x + (width - w) // 2, y + (height - h) // 2


def center_dialog(dialog, parent):
    """Place a new dialog over its owner, including on secondary monitors."""
    parent = parent._root()
    parent.update_idletasks()
    dialog.update_idletasks()
    width = max(dialog.winfo_width(), dialog.winfo_reqwidth())
    height = max(dialog.winfo_height(), dialog.winfo_reqheight())
    x, y = centered(parent.winfo_rootx(), parent.winfo_rooty(),
                    parent.winfo_width(), parent.winfo_height(), width, height)
    # Tk negative geometry offsets are relative to the screen's far edge.
    # On Windows use SetWindowPos for absolute virtual-desktop coordinates.
    if sys.platform == "win32":
        import ctypes
        user32 = ctypes.windll.user32
        user32.GetAncestor.restype = ctypes.c_void_p
        hwnd = user32.GetAncestor(ctypes.c_void_p(dialog.winfo_id()), 2)
        if hwnd and user32.SetWindowPos(ctypes.c_void_p(hwnd), None, x, y, 0, 0, 0x0015):
            return
    dialog.geometry(f"+{x}+{y}")


def _native(show):
    @wraps(show)
    def open_dialog(*args, **kwargs):
        owner = kwargs.get("parent") or tk._default_root
        if sys.platform != "win32" or owner is None:
            return show(*args, **kwargs)
        root = owner._root()
        kwargs.setdefault("parent", owner)
        root.update_idletasks()
        area = (root.winfo_rootx(), root.winfo_rooty(),
                root.winfo_width(), root.winfo_height())
        # Native dialogs run a modal loop. Catch only the first dialog
        # activation on this UI thread during this single call.
        user = ctypes.WinDLL("user32")
        user.SetWindowsHookExW.restype = ctypes.c_void_p
        user.CallNextHookEx.restype = ctypes.c_ssize_t
        placed = False

        @ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        def activate(code, window, data):
            nonlocal placed
            hwnd = ctypes.c_void_p(window)
            if code == 5 and not placed:  # HCBT_ACTIVATE
                name = ctypes.create_unicode_buffer(64)
                user.GetClassNameW(hwnd, name, len(name))
                rect = wintypes.RECT()
                if name.value == "#32770" and user.GetWindowRect(hwnd, ctypes.byref(rect)):
                    placed = True
                    x, y = centered(*area, rect.right - rect.left, rect.bottom - rect.top)
                    user.SetWindowPos(hwnd, None, x, y, 0, 0, 0x0015)
            return user.CallNextHookEx(None, code, hwnd, wintypes.LPARAM(data))

        thread = ctypes.windll.kernel32.GetCurrentThreadId()
        hook = user.SetWindowsHookExW(5, activate, None, thread)  # WH_CBT
        try:
            return show(*args, **kwargs)
        finally:
            if hook:
                user.UnhookWindowsHookEx(ctypes.c_void_p(hook))
    return open_dialog


messagebox = SimpleNamespace(**{
    name: _native(getattr(messagebox, name))
    for name in ("showinfo", "showwarning", "showerror", "askyesno")
})
filedialog = SimpleNamespace(**{
    name: _native(getattr(filedialog, name))
    for name in ("askdirectory", "askopenfilename", "askopenfilenames", "asksaveasfilename")
})

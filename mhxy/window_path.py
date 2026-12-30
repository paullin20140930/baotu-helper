"""Resolve a Windows window to its executable, excluding this assistant."""
import ctypes
from ctypes import wintypes
import os


def executable(hwnd):
    user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
    pid = wintypes.DWORD()
    user.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    if pid.value in (0, os.getpid()):
        return None
    kernel.OpenProcess.restype = wintypes.HANDLE
    handle = kernel.OpenProcess(0x1000, False, pid.value)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        size = wintypes.DWORD(32768)
        path = ctypes.create_unicode_buffer(size.value)
        if kernel.QueryFullProcessImageNameW(wintypes.HANDLE(handle), 0, path, ctypes.byref(size)):
            return path.value.casefold()
    finally:
        kernel.CloseHandle(wintypes.HANDLE(handle))
    return None

import ctypes
import sys


def enable_dpi_awareness():
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def capture_region(left, top, right, bottom):
    import mss
    from PIL import Image

    with mss.mss() as sct:
        screen = sct.monitors[0]
        min_x = screen["left"]
        min_y = screen["top"]
        max_x = min_x + screen["width"]
        max_y = min_y + screen["height"]

        left = max(min_x, left)
        top = max(min_y, top)
        right = min(max_x, right)
        bottom = min(max_y, bottom)

        monitor = {
            "left": left,
            "top": top,
            "width": max(1, right - left),
            "height": max(1, bottom - top),
        }
        sct_img = sct.grab(monitor)
        return Image.frombytes("RGB", sct_img.size, sct_img.bgra, "raw", "BGRX")

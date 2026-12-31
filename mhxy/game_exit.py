"""Recognize the in-game exit prompt before addressing its leftmost button."""
import ctypes
from ctypes import wintypes
import time


import base64
from functools import lru_cache
import cv2
import numpy as np

_EXIT_TEMPLATES = {'button': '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', 'heading': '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', 'neighbor': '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'}

@lru_cache(maxsize=64)
def _exit_template(name, scale):
    raw = np.frombuffer(base64.b64decode(_EXIT_TEMPLATES[name]), np.uint8)
    image = cv2.imdecode(raw, cv2.IMREAD_COLOR)
    return cv2.resize(image, (max(1, round(image.shape[1]*scale)),
                              max(1, round(image.shape[0]*scale))))

def exit_template_point(image):
    pixels = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)
    h, w = pixels.shape[:2]
    def match(name, scale, region):
        x,y,r,b = region
        x,y,r,b = max(0,x),max(0,y),min(w,r),min(h,b)
        t = _exit_template(name, scale)
        if r-x < t.shape[1] or b-y < t.shape[0]:
            return -1, (0,0)
        _,score,_,(px,py) = cv2.minMaxLoc(cv2.matchTemplate(
            pixels[y:b,x:r], t, cv2.TM_CCOEFF_NORMED))
        return score,(x+px+t.shape[1]//2,y+py+t.shape[0]//2)
    hits=[]
    for scale in sorted(set((.8,.9,1.,1.1,1.25,1.5,round(w/1023,2)))):
        if not .6 <= scale <= 2: continue
        score,(x,y)=match("button",scale,(0,int(h*.35),int(w*.65),h))
        if score < .85: continue
        hx,hy=round(x+170*scale),round(y-425*scale)
        nx,ny=round(x+86*scale),y
        dx,dy=round(100*scale),round(25*scale)
        hs,_=match("heading",scale,(hx-dx,hy-dy,hx+dx,hy+dy))
        ns,_=match("neighbor",scale,(nx-round(45*scale),ny-dy,nx+round(45*scale),ny+dy))
        if hs >= .80 and ns >= .80:
            hits.append((min(score,hs,ns),(x,y)))
    return max(hits)[1] if hits else None


def exit_point(rows, image):
    headings, buttons, neighbors = [], [], []
    for box, text, score in rows or ():
        if score < .80:
            continue
        text = "".join(text.split())
        left, top = box[0]
        right, bottom = box[2]
        if "确定要退出游戏" in text:
            headings.append(((left + right) / 2, top))
        elif text.startswith("退出游戏") and text[4:] in (
                "", "到主界面", "到主界面继续游戏", "到主界面继续游戏离线保护",
                "到主界面继续游戏离线保护藏宝阁"):
            n = (len(text) + 1) // 4
            width = (right - left) / n
            buttons.append((int(left + width / 2), int((top + box[3][1]) / 2), width, n))
        elif text.startswith(("到主界面", "继续游戏")):
            neighbors.append((left, (top + bottom) / 2))
    hits = []
    for x, y, width, n in buttons:
        if not (25 <= width <= 240 and 0 < x < image.width and 0 < y < image.height):
            continue
        if not any(1.2 * width < hx - x < 4 * width and 3 * width < y - hy < 9 * width
                   for hx, hy in headings):
            continue
        if n == 1 and not any(0 < nx - x < 3 * width and abs(ny - y) < width / 3
                              for nx, ny in neighbors):
            continue
        radius = int(width / 3)
        patch = image.crop((x-radius, y-5, x+radius, y+6))
        if sum(r > 110 and r > g * 1.5 and r > b * 1.25
               for r, g, b in patch.getdata()) > patch.width * patch.height * .18:
            hits.append((x, y))
    return hits[0] if len(hits) == 1 else None


def bounds(user, handle):
    rect = wintypes.RECT()
    if user.GetWindowRect(handle, ctypes.byref(rect)):
        return rect.left, rect.top, rect.right, rect.bottom


def click_button(user, hwnd, client, identity, box, point, diagnostic=None):
    """Use physical screen coordinates and report failed safety checks."""
    x, y = box[0] + point[0], box[1] + point[1]
    def fail(reason):
        if diagnostic:
            diagnostic(f"{reason}；坐标 ({x}, {y})")
        return False
    def check():
        if identity(hwnd) != client:
            return "窗口身份变化"
        if bounds(user, wintypes.HWND(hwnd)) != box:
            return "窗口位置变化"
        foreground = user.GetForegroundWindow()
        if foreground != hwnd:
            return f"前台窗口不匹配：{foreground}，目标 {hwnd}"
        child = user.WindowFromPoint(wintypes.POINT(x, y))
        root = user.GetAncestor(wintypes.HWND(child), 2) if child else None
        if root != hwnd:
            return f"点击位置窗口不匹配：child={child}, root={root}, target={hwnd}"
        return None
    reason = check()
    if reason:
        return fail(reason)
    if not user.SetCursorPos(x, y):
        return fail("SetCursorPos 失败")
    time.sleep(.09)
    actual = wintypes.POINT()
    if not user.GetCursorPos(ctypes.byref(actual)):
        return fail("GetCursorPos 失败")
    if abs(actual.x-x) > 2 or abs(actual.y-y) > 2:
        return fail(f"鼠标坐标不匹配：({actual.x}, {actual.y})")
    actual_child = user.WindowFromPoint(wintypes.POINT(actual.x, actual.y))
    if not actual_child or user.GetAncestor(wintypes.HWND(actual_child), 2) != hwnd:
        return fail("实际鼠标位置不属于目标窗口")
    if user.GetAsyncKeyState(1) & 0x8000:
        return fail("鼠标左键已按下")
    reason = check()
    if reason:
        return fail(reason)
    user.mouse_event(0x0002, 0, 0, 0, 0)
    try:
        time.sleep(.055)
    finally:
        user.mouse_event(0x0004, 0, 0, 0, 0)
    return True


def confirm(hwnd, client, identity, engine):
    from PIL import ImageGrab, ImageChops
    import numpy as np

    user = ctypes.windll.user32
    handle = wintypes.HWND(hwnd)
    user.GetForegroundWindow.restype = user.WindowFromPoint.restype = wintypes.HWND
    user.GetAncestor.restype = wintypes.HWND
    if user.IsIconic(handle):
        user.ShowWindowAsync(handle, 9)
    user.SetForegroundWindow(handle)
    for _ in range(2):
        time.sleep(.55)
        if identity(hwnd) != client or user.GetForegroundWindow() != hwnd:
            return
        box = bounds(user, handle)
        if not box:
            return
        image = ImageGrab.grab(bbox=box, all_screens=True)
        point = exit_template_point(image)
        if point is None:
            rows, _ = engine(np.asarray(image.convert("RGB"))[:, :, ::-1].copy())
            point = exit_point(rows, image.convert("RGB"))
        if not point:
            continue
        x, y = point
        patch = (x-15, y-5, x+15, y+5)
        current = ImageGrab.grab(bbox=tuple(v + box[i % 2] for i, v in enumerate(patch)),
                                 all_screens=True)
        if ImageChops.difference(image.crop(patch).convert("RGB"), current.convert("RGB")).getbbox():
            continue
        return click_button(user, hwnd, client, identity, box, point)

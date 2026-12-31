"""Recognize visible login controls without reading QR contents."""
import cv2
import numpy as np

# 32x32 bright strokes sampled from the angled green launcher 登录 button.
_LOGIN = np.unpackbits(np.frombuffer(bytes.fromhex(
    "003e3c000070070000c001800187e0c0031c18e0033004600d6002001e40015c"
    "30820086633c00c3c6350021cc6e001188430008905780041094000410040404"
    "00141a02003f02021000160010001e049000640488002708c4000e0862001511"
    "61002c83388000060f40000c05000110031002200188086001c7f0c0c0e00180"
), dtype=np.uint8)).reshape(32, 32)
_LOGIN = cv2.GaussianBlur(_LOGIN.astype(np.float32), (3, 3), .8)


def launcher_button(image, engine):
    return launcher_step(image, engine)[1]


def launcher_step(image, engine, narrow=True):
    w, h = image.size
    x, y = int(.62*w), int(.70*h)
    right, bottom = w, h
    if narrow:
        x, y = int(w * 800 / 1350), int(h * 530 / 800)
        right, bottom = int(w * 1200 / 1350), int(h * 730 / 800)
    corner = image.crop((x, y, right, bottom))
    rows = engine(corner.resize((corner.width*3, corner.height*3)))[0] or []
    for _, text, _ in rows:
        text = "".join(text.split())
        if any(t in text for t in ("下载", "更新中", "正在更新", "修复")) or (text.rstrip("%％").isdigit() and text.endswith(("%", "％"))):
            return "下载或更新中，等待登录按钮", None
    hsv = cv2.cvtColor(np.asarray(corner), cv2.COLOR_RGB2HSV)
    green = cv2.inRange(hsv, (30, 80, 35), (85, 255, 255))
    # Some versions use horizontal lettering instead of the angled glyphs.
    for box, text, confidence in rows:
        if confidence >= .85 and text.replace(" ", "") in ("登录", "登录游戏", "进入游戏"):
            cx, cy = np.rint(np.mean(box, axis=0) / 3).astype(int)
            radius = max(3, round(h * .05))
            patch = green[max(0, cy-radius):cy+radius, max(0, cx-radius):cx+radius]
            if patch.size and patch.mean() > 65:
                return "登录", (x + int(cx), y + int(cy))
    gray = np.asarray(corner.convert("L"))
    best, point = .60, None
    for ratio in np.arange(.075, .19, .005):
        scale = 32 / (h * ratio)
        small = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        strokes = cv2.GaussianBlur((small > 185).astype(np.float32), (3, 3), .8)
        if min(strokes.shape) < 32:
            continue
        scores = cv2.matchTemplate(strokes, _LOGIN, cv2.TM_CCOEFF_NORMED)
        _, score, _, (a, b) = cv2.minMaxLoc(scores)
        if score > best:
            patch = green[int(b/scale):int((b+32)/scale), int(a/scale):int((a+32)/scale)]
            if patch.mean() > 75:
                best = score
                point = x + round((a+16)/scale), y + round((b+16)/scale)
    if point:
        return "登录", point
    if narrow:
        return launcher_step(image, engine, narrow=False)
    return "等待启动器", None


def login_step(image, launcher, engine):
    if launcher:
        return launcher_step(image, engine)
    # Only accept the exact button label in the lower right of the login client.
    x, y = int(image.width * .76), int(image.height * .80)
    corner = image.crop((x, y, image.width, image.height))
    for box, text, score in engine(corner)[0] or []:
        if score >= .85 and text.replace(" ", "") == "下一步":
            cx, cy = map(int, np.mean(box, axis=0))
            if 0 < cx < corner.width and 0 < cy < corner.height:
                return "下一步", (x + cx, y + cy)
    # Only the central login panel is relevant. Keep coordinates window-relative.
    left, top = image.width // 5, image.height // 4
    panel = image.crop((left, top, image.width-left, image.height-top))
    labels = {text.replace(" ", ""): box for box, text, score in engine(panel)[0] or []
              if score >= .70}
    if "扫码登录" in labels and "普通登录" in labels:
        found, points = cv2.QRCodeDetector().detect(np.asarray(panel.convert("L")))
        if found:
            x, y, size, _ = cv2.boundingRect(points)
            if ((left+x+size/2)/image.width < .65 and .07 < size/image.width < .4):
                return "扫码就绪", None
        if not any("二维码" in text for text in labels):
            cx, cy = map(int, np.mean(labels["扫码登录"], axis=0))
            return "扫码登录", (left+cx, top+cy)
    return "等待登录页", None

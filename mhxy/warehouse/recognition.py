import base64
import cv2
import numpy as np
from .anchor import ANCHOR

ANCH = cv2.imdecode(np.frombuffer(base64.b64decode(ANCHOR), np.uint8), 0)

def locate(image):
    rgb = np.asarray(image.convert('RGB'))
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    if gray.shape[0] < 205 or gray.shape[1] < 255:
        return None
    scores = cv2.matchTemplate(gray, ANCH, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x,y) = cv2.minMaxLoc(scores)
    x,y = x-56,y+55
    if score < .82 or x < 0 or y < 30 or x+254 > image.width or y+203 > image.height:
        return None
    return x,y

def selected_tab(image, origin):
    """Identify the single depressed tab by its rim and dark inset, not its text."""
    rgb = np.asarray(image)
    x, y = origin
    hits = []
    for i in range(20):
        left, top = (x + 21*i, y + 211) if i < 7 else (x + 8 + 21*(i-7), y + 252)
        patch = rgb[top:top+4, left+4:left+15, 2]
        if patch.shape != (4, 11):
            continue
        rim, inset = np.median(patch[0]), np.median(patch[1:])
        if 115 <= rim <= 185 and inset < 95 and rim - inset > 55:
            hits.append(i+1)
    return hits[0] if len(hits) == 1 else None


def cells(image, origin):
    x,y = origin
    return [image.crop((x+round(c*50.6)+3,y+round(r*50.6)+3,
                        x+round((c+1)*50.6)-3,y+round((r+1)*50.6)-3))
            for r in range(4) for c in range(5)]

def feature(image):
    a = cv2.resize(np.asarray(image.convert('RGB')), (40,40)).astype(np.float32)
    # Ignore the stack number and decorative cell corners.
    a[:12,:17] = (181,174,208)
    return a

def empty(image):
    a = feature(image)[8:35,8:35]
    return float(np.mean(np.max(abs(a-np.array([181,174,208])),axis=2)>30)) < .06

def distance(a,b):
    return float(np.mean(abs(a-b)))

# Shape-oriented matcher; keep distance() unchanged for screen stability checks.
SHAPE_THRESHOLD = 0.07


def shape_feature(image):
    pixels = cv2.resize(np.asarray(image.convert('RGB')), (40, 40))
    # Discard the stack count and cell frame before extracting edges.
    bg = (181, 174, 208)
    pixels[:12, :17] = bg
    pixels[:2] = pixels[-2:] = bg
    pixels[:, :2] = pixels[:, -2:] = bg
    # Only geometry survives: foreground occupancy and unsigned contours.
    mask = np.max(np.abs(pixels.astype(np.int16) - bg), axis=2) > 30
    gray = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    inside = cv2.erode(mask.astype(np.uint8), np.ones((3, 3), np.uint8))
    edges = (mask != inside) | ((cv2.Canny(gray, 45, 100) > 0) & (inside > 0))
    planes = np.stack((mask, edges > 0), axis=2).astype(np.float32)
    return cv2.GaussianBlur(planes, (3, 3), 0)


def shape_distance(a, b):
    padded = cv2.copyMakeBorder(a, 2, 2, 2, 2, cv2.BORDER_CONSTANT)
    scores = cv2.matchTemplate(padded, b, cv2.TM_CCORR_NORMED)
    return max(0.0, 1.0 - float(scores.max()))

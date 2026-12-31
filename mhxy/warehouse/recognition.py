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
SHAPE_THRESHOLD = 0.20

def shape_feature(image):
    a = cv2.resize(np.asarray(image.convert('RGB')), (40, 40)).astype(np.float32)
    bg = np.array([181, 174, 208], dtype=np.float32)
    gray = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
    base = float(cv2.cvtColor(bg.reshape(1,1,3), cv2.COLOR_RGB2GRAY)[0,0])
    shape = np.abs(gray-base) / 255.0
    shape = cv2.GaussianBlur(shape, (3,3), 0)
    shape[:12,:17] = 0
    shape[:2] = shape[-2:] = 0
    shape[:,:2] = shape[:,-2:] = 0
    return shape

def shape_distance(a, b):
    best = 1.0
    for dy in range(-2,3):
        for dx in range(-2,3):
            q = np.roll(b, (dy,dx), (0,1))
            score = float(np.sum(np.abs(a-q)) / max(1e-6, np.sum(a+q)))
            best = min(best, score)
    return best

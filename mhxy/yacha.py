"""Offline nameplate detection. Coordinates are relative to the captured client."""
import re
from time import monotonic

import cv2
import numpy as np
from PIL import Image


def candidates(rgb):
    # Hue 30 is yellow in OpenCV. Close the gaps between Chinese glyphs.
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    mask = cv2.inRange(hsv, (14, 75, 130), (38, 255, 255))
    joined = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 9), np.uint8))
    contours, _ = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if 9 <= h <= 42 and 2.6 <= w/h <= 5.6 and w >= 35:
            ink = mask[y:y+h, x:x+w]
            density = cv2.countNonZero(ink) / (w*h)
            if .08 <= density <= .80:
                boxes.append((x, y, w, h))
    return mask, sorted(boxes, key=lambda b: abs(b[2]/b[3]-4))


def matches(text, score):
    word = re.sub(r'\s+', '', text)
    return score >= .78 and word in ("梦魇夜叉", "夢魘夜叉", "梦夜叉", "梦魔夜叉")


class Detector:
    def __init__(self, engine):
        self.engine = engine
        self.cache = []
        self.offset = 0

    def detect(self, rgb, limit=6):
        mask, boxes = candidates(rgb)
        # Rotate through busy scenes rather than starving less central labels.
        start = self.offset % max(1, len(boxes))
        self.offset = start + (limit or 0)
        now = monotonic()
        self.cache = [entry for entry in self.cache if entry[0] > now]
        hits = []
        attempts = 0
        for box in boxes[start:] + boxes[:start]:
            x, y, w, h = box
            ink = mask[y:y+h, x:x+w]
            signature = cv2.resize(ink, (64, 16), interpolation=cv2.INTER_AREA)
            hit = next((ok for _, ref, ok in self.cache
                        if cv2.mean(cv2.absdiff(signature, ref))[0] < 7), None)
            if hit is None:
                if limit and attempts >= limit:
                    continue
                attempts += 1
                first = self.read(rgb[y:y+h, x:x+w])
                hit = matches(*first)
                if not hit:
                    second = self.read(cv2.cvtColor(ink, cv2.COLOR_GRAY2RGB))
                    hit = matches(*second)
                    # Tiny labels often lose 魇. Require two independent renderings
                    # to agree on all three other characters for a tentative alert.
                    if h <= 13 and not hit:
                        hit = all(score >= .78 and re.fullmatch("梦.夜叉", text)
                                  for text, score in (first, second))
                self.cache.append((now + (2 if hit else .45), signature, hit))
                self.cache = self.cache[-48:]
            if hit:
                hits.append(box)
        return hits

    def read(self, crop):
        padded = cv2.copyMakeBorder(crop, 2, 2, 2, 2, cv2.BORDER_CONSTANT)
        large = cv2.resize(padded, (208, 56), interpolation=cv2.INTER_CUBIC)
        result, _ = self.engine(Image.fromarray(large), use_det=False, use_cls=False)
        return result[0] if result else ("", 0)


class Alerts:
    """One sound per encounter, with a grace period for briefly obscured labels."""
    def __init__(self):
        self.last_seen = float("-inf")

    def update(self, hits, now):
        if not hits:
            return False
        notify = now - self.last_seen > 1.5
        self.last_seen = now
        return notify

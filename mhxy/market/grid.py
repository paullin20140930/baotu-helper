"""Locate the native-size stall grid from repeated price fields."""
import cv2
import numpy as np


def locate(image):
    mask = cv2.inRange(np.asarray(image), (130, 130, 135), (220, 220, 230))
    stats = cv2.connectedComponentsWithStats(mask)[2]
    fields = [(int(x+w), int(y), int(w)) for x,y,w,h,s in stats
              if 56 <= w <= 72 and 16 <= h <= 20 and s > 350]
    best = []
    for side, width, dx, dy, cols in [('sell', 63, 153, 62, 4), ('buy', 70, 160, 59, 2)]:
        candidates = [(x,y) for x,y,w in fields if width-6 <= w <= width+1]
        for left, top in candidates:
            cells = []
            for x,y in candidates:
                i, j = round((x-left)/dx), round((y-top)/dy)
                if (0 <= i < cols and 0 <= j < 5 and abs(x-left-i*dx) <= 2
                        and abs(y-top-j*dy) <= 2):
                    cells.append((y,x-width))
            if len(cells) > len(best):
                best = cells
                kind = side
    if len(best) < 2:
        return None
    x0 = max(0, min(x for y,x in best)-92)
    y0 = max(0, min(y for y,x in best)-104)
    crop = image.crop((x0, y0, min(image.width, max(x for y,x in best)+76),
                       min(image.height, max(y for y,x in best)+25)))
    return crop, kind, [(x-x0,y-y0) for y,x in sorted(best)]

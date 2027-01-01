"""Read the small white, black-outlined stack counter on original slot crops."""
import io
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image

# Six pixels wide, ten high, eight-pixel advance. Each byte describes a row.
_GLYPHS = (
    "30488484848484844830", "1070101010101010107c",
    "3844440408081020447c", "38444404180404444438",
    "0808182828487c08081c", "7c404078440404444438",
    "304880b8c48484844438", "7c440808081010101010",
    "78848484784884848478", "708884848c7404044830",
)
_INK = np.unpackbits(np.frombuffer(bytes.fromhex("".join(_GLYPHS)), np.uint8)).reshape(10, 10, 8)
_INK = np.pad(_INK[:, :, :6], ((0, 0), (1, 1), (1, 1)))
_EDGE = np.stack([cv2.dilate(d, np.ones((3, 3), np.uint8)) - d for d in _INK])
_INK = _INK.reshape(10, -1).astype(np.float32)
_EDGE = _EDGE.reshape(10, -1).astype(np.float32)


def _digit(patches):
    bright = (patches > 180).astype(np.float32)
    dark = (patches < 95).astype(np.float32)
    scores = (bright @ _INK.T / _INK.sum(axis=1) + dark @ _EDGE.T / _EDGE.sum(axis=1)) / 2
    pos, digit = divmod(int(scores.argmax()), 10)
    if scores[pos, digit] < .90:
        return pos, None if scores[pos, digit] > .71 else -1
    return pos, digit


@lru_cache(maxsize=3000)
def quantity(blob):
    if not blob:
        return None
    with Image.open(io.BytesIO(blob)) as image:
        gray = np.asarray(image.crop((0, 0, 36, 14)).convert("L"))
    # Grid rounding shifts the first digit by a pixel. Later digits share its baseline.
    if np.count_nonzero(gray[:, :10] < 95) < 12:
        return 1
    offsets = [(x, y) for y in range(3) for x in range(4)]
    patches = np.stack([gray[y:y+12, x:x+8].ravel() for x, y in offsets])
    pos, number = _digit(patches)
    if number == -1:
        return 1
    if not number:
        return None
    x, y = offsets[pos]
    for start in range(x+8, 29, 8):
        _, digit = _digit(gray[y:y+12, start:start+8].reshape(1, -1))
        if digit == -1:
            break
        if digit is None:
            return None
        number = number*10 + digit
    return number

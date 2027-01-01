"""Recognize new 梦魇夜叉 system messages in a scrolling chat panel."""
from pathlib import Path
from collections import deque
from threading import Condition, Event, Thread
import os
import re

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

MAPS = ("大唐境外", "花果山", "北俱芦洲", "长寿郊外")
SPELLINGS = {"大唐境处": "大唐境外", "长寿郊处": "长寿郊外",
             "北俱芦州": "北俱芦洲", "北俱庐州": "北俱芦洲", "北俱庐洲": "北俱芦洲"}


def map_name(text):
    text = re.sub(r"\s+", "", text)
    for name in MAPS:
        if text.startswith(name):
            return name
    return SPELLINGS.get(text[:4])


def red_ink(rgb):
    red, green, blue = cv2.split(rgb)
    return cv2.subtract(red, cv2.max(green, blue))


def font_templates(font_path):
    # Until real samples are available, use locally installed Windows Song glyphs.
    try:
        font = ImageFont.truetype(str(font_path), 14)
    except OSError:
        return {}
    result = {}
    for name in ("北俱芦洲", "长寿郊外"):
        image = Image.new("L", (60, 24))
        ImageDraw.Draw(image).text((1, 0), name, font=font, fill=255)
        if image.getbbox():
            result[name] = np.asarray(image.crop(image.getbbox()))
    return result


class Notices:
    def __init__(self, engine):
        self.engine = engine
        with np.load(Path(__file__).with_name("notice.npz")) as data:
            self.phrase = data["phrase"]
            self.templates = {"大唐境外": data["datang"], "花果山": data["huaguo"]}
        if os.environ.get("WINDIR"):
            self.templates.update(font_templates(Path(os.environ["WINDIR"]) / "Fonts/simsun.ttc"))
        self.seen = []
        self.ready = False

    def rows(self, rgb):
        # Look for 夜叉跑到了 followed by a red map, not a yellow NPC name.
        gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        h, w = self.phrase.shape
        if gray.shape[0] < h or gray.shape[1] < w:
            return
        # The final 了 can wrap together with the map. Locate 夜叉跑到
        # first, then verify either the complete phrase or a red continuation.
        prefix = self.phrase[:, :58]
        scores = cv2.matchTemplate(gray, prefix, cv2.TM_CCOEFF_NORMED)
        for y, x in zip(*np.where(scores >= .66)):
            x, y = int(x), int(y)
            if y < 2 or y+15 > gray.shape[0]:
                continue
            location = rgb[y-2:y+15, x+w-3:x+w+67]
            if (location.shape[1] < 41 or
                    np.count_nonzero(red_ink(location[:, 3:43]) > 35) < 15 or
                    cv2.matchTemplate(gray[y:y+h, x:x+w], self.phrase, cv2.TM_CCOEFF_NORMED)[0, 0] < .66):
                if scores[y, x] < .80 or y+31 > len(gray):
                    continue
                # Detached chat starts at column zero. Allow 了 on either line.
                line = rgb[y+14:y+31, :88]
                ink = red_ink(line) > 35
                columns = np.flatnonzero(ink.sum(axis=0) >= 2)
                if not len(columns) or columns[0] > 22 or ink.sum() < 40:
                    continue
                start = max(0, int(columns[0])-2)
                location = line[:, start:start+70]
            # Relative positions survive scrolling. Include the player above so
            # two simultaneous announcements in the same map stay distinct.
            previous = gray[y-18:y-2, max(0,x-12):x+130] if y >= 18 else None
            signature = cv2.resize(location, (40, 10), interpolation=cv2.INTER_AREA)
            yield signature, previous, location

    def read(self, location):
        ink = red_ink(location)
        for name, glyph in self.templates.items():
            if glyph.shape[0] > ink.shape[0] or glyph.shape[1] > ink.shape[1]:
                continue
            similarity = cv2.matchTemplate(ink, glyph, cv2.TM_CCOEFF_NORMED)
            if cv2.minMaxLoc(similarity)[1] >= .78:
                return name
        image = Image.fromarray(location)
        for scale in (4, 3):
            result, _ = self.engine(image.resize((image.width*scale, image.height*scale)),
                                    use_det=False, use_cls=False)
            if result:
                name = map_name(result[0][0])
                if name:
                    return name
        return "地点待确认"

    def update(self, rgb, now, screenshot=False):
        recent = [entry for entry in self.seen if now-entry[0] < 12]
        fresh, current = [], []
        for signature, previous, location in self.rows(rgb):
            for index, (_, ref, before) in enumerate(recent):
                if cv2.absdiff(signature, ref).mean() > 12:
                    continue
                if previous is not None and before is not None and previous.shape == before.shape:
                    if cv2.absdiff(previous, before).mean() > 15:
                        continue
                recent.pop(index)
                break
            else:
                if self.ready or screenshot:
                    fresh.append(self.read(location))
            # Copy only the tiny fingerprint, never retain a full frame.
            current.append((now, signature, None if previous is None else previous.copy()))
        self.seen = (recent + current)[-64:]
        self.ready = True
        return fresh


def chat_area(game):
    """Include the game's detached chat window when docked to its left."""
    import ctypes
    from ctypes import wintypes
    x, y, width, height = game
    user = ctypes.windll.user32
    user.WindowFromPoint.restype = user.GetAncestor.restype = wintypes.HWND
    child = user.WindowFromPoint(wintypes.POINT(x-16, y+height//2))
    if child:
        root = user.GetAncestor(wintypes.HWND(child), 2)
        title = ctypes.create_unicode_buffer(256)
        rect = wintypes.RECT()
        if (root and user.GetWindowTextW(wintypes.HWND(root), title, len(title))
                and "梦幻西游" in title.value and "聊天" in title.value
                and user.GetWindowRect(wintypes.HWND(root), ctypes.byref(rect))
                and 150 <= rect.right-rect.left <= 900 and rect.bottom > rect.top):
            return rect.left, rect.top, rect.right-rect.left, rect.bottom-rect.top
    return x, y, min(width, 520), height


class ChatFrames:
    """Reuse one recent chat crop across monitors bound to the same window."""
    def __init__(self):
        from threading import Lock
        self.lock = Lock()
        self.key = self.rgb = None
        self.until = 0

    def grab(self, screen, target, box):
        from time import monotonic
        with self.lock:
            key = target, box
            if self.key != key or monotonic() >= self.until:
                x, y, w, h = box
                shot = screen.grab(dict(left=x, top=y, width=w, height=h))
                self.rgb = cv2.cvtColor(np.asarray(shot), cv2.COLOR_BGRA2RGB)
                self.key = key
                self.until = monotonic() + .035
            return self.rgb


chat_frames = ChatFrames()


# Allow the same frame to be shared by concurrent watchers, but never reuse it
# for the next 50 ms sample. Scene detector timing is independent.
CHAT_INTERVAL = .05


class ChatWorker:
    """Buffer short-lived notices without running OCR at the capture rate."""
    def __init__(self, stop, process, interval, candidate):
        self.stop = stop
        self.closed = Event()
        self.process = process
        self.interval = interval
        self.candidate = candidate
        self.pending = deque(maxlen=7)
        self.ready = Condition()
        self.latest = None
        self.previous = None
        self.error = None
        self.matches = 0

    def submit(self, rgb, *context):
        if self.previous is not None and self.previous.shape == rgb.shape:
            if self.previous is rgb or not cv2.norm(self.previous, rgb, cv2.NORM_INF):
                return
        first = self.previous is None
        self.previous = rgb
        count = self.candidate(rgb)
        item = (rgb, *context)
        if first:
            # Never evict the baseline while the model is loading.
            Thread(target=self._run, args=(item,), daemon=True).start()
        else:
            with self.ready:
                if count > self.matches:
                    self.pending.append(item)
                    self.latest = None
                else:
                    # Coalesce ordinary scrolling instead of queuing stale OCR.
                    self.latest = item
                self.ready.notify()
        self.matches = count

    def _run(self, item):
        try:
            while not self.stop.is_set() and not self.closed.is_set():
                self.process(*item)
                if self.closed.wait(self.interval):
                    return
                with self.ready:
                    while not self.pending and self.latest is None:
                        if self.closed.is_set() or self.stop.is_set():
                            return
                        self.ready.wait(.25)
                    if self.pending:
                        item = self.pending.popleft()
                    else:
                        item, self.latest = self.latest, None
        except Exception as exc:
            self.error = exc

    def check(self):
        if self.error is not None:
            raise self.error

    def close(self):
        self.closed.set()
        with self.ready:
            self.ready.notify()


def phrase_filter(disha=False):
    """Cheap priority hint only. Full readers still validate each message."""
    with np.load(Path(__file__).with_name("notice.npz")) as data:
        phrase = data["disha_phrase" if disha else "phrase"]
    if not disha:
        phrase = phrase[:, :58]
    h, w = phrase.shape

    def matches(rgb):
        # Player names can push the Yacha phrase to the far right.
        strip = rgb[:, :w+125] if disha else rgb
        if strip.shape[0] < h or strip.shape[1] < w:
            return False
        if disha:
            strip = (strip[:, :, 2] > 165).astype(np.uint8)
        else:
            strip = cv2.cvtColor(strip, cv2.COLOR_RGB2GRAY)
        scores = cv2.matchTemplate(strip, phrase, cv2.TM_CCOEFF_NORMED)
        hits = scores.max(axis=1) >= (.75 if disha else .66)
        return int(hits[0]) + np.count_nonzero(hits[1:] & ~hits[:-1])

    return matches


def star_filter():
    """Locate the fixed opening of a star announcement before running OCR."""
    with np.load(Path(__file__).with_name("notice.npz")) as data:
        phrase = data["star_phrase"]
    height, width = phrase.shape

    def matches(rgb):
        if rgb.shape[0] < height or rgb.shape[1] < width:
            return 0
        ink = (rgb[:, :, 1:3].max(axis=2) > 168).astype(np.uint8)
        scores = cv2.matchTemplate(ink, phrase, cv2.TM_CCOEFF_NORMED)
        hits = scores.max(axis=1) >= .65
        return int(hits[0]) + np.count_nonzero(hits[1:] & ~hits[:-1])

    return matches

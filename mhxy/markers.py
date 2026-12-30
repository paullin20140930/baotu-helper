"""Visual tracking only. Audio notifications use raw detections."""
from dataclasses import dataclass


def bounds(box, name, size):
    x, y, w, h = box
    # Tiangang and unidentified Disha hits cover only part of the nameplate.
    center = x + w//2
    if name.startswith("天"):
        center = x + w
    elif "星级待确认" in name:
        center = x - h//2
    return (max(1, min(x-5, center-3*h)), max(1, y-7*h),
            min(size[0]-2, max(x+w+5, center+3*h)), min(size[1]-2, y+h+5))


@dataclass
class Marker:
    box: tuple
    name: str
    first: float
    seen: float

    def bright(self, now):
        # Three bright pulses, then a steady red outline.
        phase = int((now-self.first)/.12)
        return phase < 6 and phase % 2 == 0


class Markers:
    def __init__(self):
        self.items = []

    def visible(self, now):
        self.items = [m for m in self.items if now < m.seen + .3]
        return [(m.box, m.name, m.bright(now)) for m in self.items]

    def update(self, hits, names, now):
        self.visible(now)
        remaining = self.items.copy()
        current = []
        for i, box in enumerate(hits):
            name = names[i] if names else ""
            x, y, w, h = box
            def distance(m):
                a, b, width, _ = m.box
                return (a+width/2-x-w/2)**2 + (b-y)**2

            match = min((m for m in remaining if m.name == name), key=distance, default=None)
            if match and distance(match) <= (10*h)**2:
                remaining.remove(match)
                current.append(Marker(box, name, match.first, now))
            else:
                current.append(Marker(box, name, now, now))
        self.items = current + remaining

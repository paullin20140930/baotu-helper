import os
from pathlib import Path
import unittest
from unittest.mock import Mock

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from mhxy.yacha import Alerts, Detector, candidates, matches
from mhxy.yacha_desktop import Yacha


def scene(x, color=(248, 196, 45)):
    rgb = np.zeros((180, 360, 3), dtype=np.uint8)
    for i in range(4):
        left = x + 15*i
        rgb[40:54, left:left+12:3] = color
        rgb[40:54:5, left:left+12] = color
    return rgb


class YachaTests(unittest.TestCase):
    def test_move_and_cache(self):
        engine = Mock(return_value=([["梦魇夜叉", .98]], None))
        detector = Detector(engine)
        for x in (50, 80, 155):
            self.assertEqual(detector.detect(scene(x)), [(x, 40, 57, 14)])
        engine.assert_called_once()
        self.assertFalse(detector.detect(scene(50, (30, 255, 80))))

    def test_negative(self):
        self.assertFalse(matches("梦魇夜叉", .5))
        self.assertFalse(matches("摄魂追魄地狂星", .99))
        self.assertFalse(matches("发现梦魇夜叉", .99))
        self.assertFalse(Detector(Mock(return_value=([], None))).detect(scene(50)))

    def test_alerts(self):
        alerts = Alerts()
        self.assertTrue(alerts.update([1], 1))
        self.assertFalse(alerts.update([], 1.2))
        self.assertFalse(alerts.update([1], 1.5))
        self.assertTrue(alerts.update([1], 3.2))

    def test_leave(self):
        page = Yacha.__new__(Yacha)
        page.frame, page.timer, page.stop_event = Mock(), "timer", Mock()
        page.overlay, page.file, page.start, page.status, page.preview = [Mock() for _ in range(5)]
        stop, overlay = page.stop_event, page.overlay
        page.leave()
        page.frame.after_cancel.assert_called_once_with("timer")
        stop.set.assert_called_once()
        overlay.destroy.assert_called_once()

    @unittest.skipUnless(os.getenv("MARKET_OCR_TEST") == "1", "需启用真实 OCR")
    def test_ocr(self):
        from mhxy.ocr import create_engine
        detector = Detector(create_engine())
        for path in (Path(__file__).parent / "fixtures/tiandi").glob("{0B54*.jpg"):
            with Image.open(path) as im:
                self.assertFalse(detector.detect(np.asarray(im), limit=None))
        font = Path("/System/Library/Fonts/STHeiti Medium.ttc")
        if not font.exists():
            self.skipTest("合成样本需要本机黑体")
        for size in [12, 14, 16, 18, 22]:
            im = Image.new("RGB", (800, 600), "#342735")
            ImageDraw.Draw(im).text((125, 140), "梦魇夜叉",
                                    font=ImageFont.truetype(str(font), size), fill="yellow")
            self.assertEqual(len(detector.detect(np.asarray(im))), 1, size)

    def test_real_nameplates_and_movement(self):
        from mhxy.yacha import shadow_edges
        root = Path(__file__).parent / "fixtures/yacha"
        engine = Mock(side_effect=AssertionError("template must not wait for OCR"))
        detector = Detector(engine)
        for i, (name, x, y, w, h) in enumerate([
            ("huaguoshan.jpg", 347, 483, 62, 16),
            ("beiju.jpg", 710, 562, 50, 13),
        ]):
            with Image.open(root / name) as im:
                rgb = np.asarray(im.convert("RGB"))
            # The distributed asset contains only binary shadow masks.
            edges = shadow_edges(rgb)[y:y+h, x:x+w]
            np.testing.assert_array_equal(detector.shapes[i], (edges > 22).astype("uint8")*255)
            self.assertEqual(detector.detect(rgb), [(x, y, w, h)])
            shifted = np.roll(rgb, (36, -130), axis=(0, 1))
            self.assertEqual(detector.detect(shifted), [(x-130, y+36, w, h)])
            self.assertFalse(detector.detect(rgb[:8, :8]))

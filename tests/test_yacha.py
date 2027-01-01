import os
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from tests.fixture_paths import TIANDI, YACHA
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

    def test_realtime_ocr_budget_rotates(self):
        # Different masks avoid matching the cache across unrelated labels.
        mask = np.zeros((60, 240), dtype=np.uint8)
        boxes = [(i*60, 10, 60, 16) for i in range(4)]
        for i, (x, y, w, h) in enumerate(boxes):
            mask[y:y+h, x+i*14:x+i*14+10] = 255
        rgb = np.repeat(mask[:, :, None], 3, axis=2)
        engine = Mock(return_value=([], None))
        detector = Detector(engine)
        with patch("mhxy.yacha.find_shapes", return_value=[]), \
                patch("mhxy.yacha.candidates", return_value=(mask, boxes)), \
                patch("mhxy.yacha.monotonic", return_value=10):
            self.assertFalse(detector.detect(rgb, limit=2))
            self.assertEqual(engine.call_count, 4)
            self.assertFalse(detector.detect(rgb, limit=2))
            self.assertEqual(engine.call_count, 8)
            self.assertFalse(detector.detect(rgb, limit=2))
            self.assertEqual(engine.call_count, 8)
            self.assertFalse(Detector(engine).detect(rgb, limit=None))
            self.assertEqual(engine.call_count, 16)

    def test_negative_cache_starts_after_ocr(self):
        with patch("mhxy.yacha.monotonic", return_value=10) as clock:
            def slow(*args, **kwargs):
                clock.return_value += .8
                return [], None
            engine = Mock(side_effect=slow)
            detector = Detector(engine)
            self.assertFalse(detector.detect(scene(50), limit=2))
            self.assertEqual(engine.call_count, 2)
            clock.return_value = 12.5  # 0.9 seconds after OCR completed
            self.assertFalse(detector.detect(scene(50), limit=2))
            self.assertEqual(engine.call_count, 2)
            clock.return_value = 13.2
            self.assertFalse(detector.detect(scene(50), limit=2))
            self.assertEqual(engine.call_count, 4)

    def test_monitor_ocr_threads_are_opt_in(self):
        from mhxy.ocr import create_engine
        with patch("rapidocr_onnxruntime.RapidOCR") as rapid:
            create_engine(threads=1)
            rapid.assert_called_once_with(intra_op_num_threads=1, inter_op_num_threads=1)
            rapid.reset_mock()
            create_engine()
            rapid.assert_called_once_with()

    def test_scene_pause_leaves_cpu_time(self):
        from mhxy.yacha_desktop import scene_pause
        self.assertAlmostEqual(scene_pause("梦魇夜叉", .02), .13)
        self.assertAlmostEqual(scene_pause("梦魇夜叉", .12), .06)
        self.assertAlmostEqual(scene_pause("梦魇夜叉", .4), .2)
        self.assertAlmostEqual(scene_pause("天地", .02), .02)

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

    def test_leave_keeps_live_monitor(self):
        # Navigation is no longer equivalent to stopping the monitor.
        page = Yacha.__new__(Yacha)
        page.frame, page.timer, page.stop_event = Mock(), "timer", Mock()
        page.overlay, page.file, page.start, page.status, page.preview = [Mock() for _ in range(5)]
        stop, overlay = page.stop_event, page.overlay
        self.assertTrue(page.leave())
        page.frame.after_cancel.assert_not_called()
        stop.set.assert_not_called()
        overlay.destroy.assert_not_called()

    @unittest.skipUnless(os.getenv("MARKET_OCR_TEST") == "1", "需启用真实 OCR")
    def test_ocr(self):
        from mhxy.ocr import create_engine
        detector = Detector(create_engine())
        with Image.open(TIANDI / "dikuang.jpg") as im:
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
        root = YACHA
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

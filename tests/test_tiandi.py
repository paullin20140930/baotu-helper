import os
import unittest
from unittest.mock import Mock

import numpy as np

from tests.fixture_paths import TIANDI, load_rgb
from mhxy.tiandi import Tiandi


class TiandiTests(unittest.TestCase):
    def test_filters_and_tracking(self):
        earth = load_rgb(TIANDI / "dikuang.jpg")
        sky = load_rgb(TIANDI / "tianying.jpg")
        detector = Tiandi()
        self.assertEqual(detector.detect(earth), [(602, 537, 48, 16)])
        self.assertEqual(detector.names, ["地狂星"])
        self.assertEqual(detector.detect(np.roll(earth, -90, axis=1)), [(512, 537, 48, 16)])
        self.assertFalse(Tiandi(earth=False).detect(earth))
        only_earth = Tiandi(sky=False)
        only_earth.engine = Mock(return_value=([], None))
        self.assertFalse(only_earth.detect(sky))
        combined = np.vstack([earth, np.pad(sky, ((0, 0), (0, earth.shape[1]-sky.shape[1]), (0, 0)))])
        self.assertEqual(len(detector.detect(combined)), 2)
        self.assertCountEqual(detector.names, ["天英星", "地狂星"])

    def test_disha_without_prefix(self):
        rgb = load_rgb(TIANDI / "dikuang.jpg")[530:560, 520:660]
        detector = Tiandi(sky=False)
        detector.engine = Mock(return_value=([], None))
        rgb[:, :82] = 0
        for frame in (rgb, rgb[:, 82:]):
            self.assertEqual(len(detector.detect(frame)), 1)
            self.assertEqual(detector.names, ["地狂星"])
        rgb[:, 82:100] = 0
        self.assertFalse(detector.detect(rgb))

    def test_small_suffix_requires_disha(self):
        detector = Tiandi(sky=False)
        rgb = load_rgb(TIANDI / "tianying.jpg")
        detector.engine = Mock(return_value=([["天英星", .98]], None))
        self.assertFalse(detector.detect(rgb))
        detector.engine.return_value = ([["地狂星", .92]], None)
        self.assertTrue(detector.detect(rgb))
        self.assertEqual(detector.names[0], "地狂星")

    @unittest.skipUnless(os.getenv("MARKET_OCR_TEST") == "1", "需启用真实 OCR")
    def test_dizhou_at_client_bottom(self):
        rgb = load_rgb(TIANDI / "dizhou_bottom.jpg")
        detector = Tiandi()
        for bottom in range(813, 820):
            with self.subTest(bottom=bottom):
                hits = detector.detect(rgb[45:bottom, :1024])
                self.assertEqual(detector.names, ["地周星"])
                self.assertEqual(hits[0][1], 757)
        self.assertFalse(detector.detect(rgb[45:812, :1024]))

    def test_partial_star_still_requires_ocr_confirmation(self):
        detector = Tiandi(sky=False)
        detector.engine = Mock(return_value=([["地周星", .77]], None))
        self.assertFalse(detector.detect(load_rgb(TIANDI / "dizhou_bottom.jpg")[750:813, 500:650]))
        detector.engine.assert_called()

    def test_bottom_label_above_outline(self):
        from mhxy.yacha_desktop import Yacha
        page = Yacha.__new__(Yacha)
        page.overlay, page.canvas = Mock(), Mock()
        page.mark((0, 0, 1024, 768), [(563, 757, 39, 14)], ["地周星"])
        label = page.canvas.create_text.call_args
        self.assertEqual(label.kwargs["anchor"], "sw")
        self.assertLess(label.args[1], page.canvas.create_rectangle.call_args.args[1])

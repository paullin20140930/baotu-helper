import os
import unittest
from unittest.mock import Mock

import numpy as np

from tests.fixture_paths import TIANDI, load_rgb
from mhxy.tiandi import Tiandi


class TiandiTests(unittest.TestCase):
    def test_flying_overlap_without_ocr(self):
        rgb = load_rgb(TIANDI / "flying_overlap.png")
        detector = Tiandi()
        detector.engine = Mock(side_effect=AssertionError("glyphs must confirm before OCR"))
        for frame, box in [(rgb, (78, 18, 39, 14)),
                           (np.pad(rgb, ((11, 9), (50, 60), (0, 0))), (128, 29, 39, 14))]:
            self.assertEqual(detector.detect(frame), [box])
            self.assertEqual(detector.names, ["地煞星"])
        detector.engine.assert_not_called()
        self.assertFalse(Tiandi(earth=False).detect(rgb))

    def test_flying_partial_title_needs_star_and_both_glyphs(self):
        rgb = load_rgb(TIANDI / "flying_overlap.png")
        detector = Tiandi(sky=False)
        detector.engine = Mock(return_value=([], None))
        # No 星, no prefix, or only one of the two visible title glyphs.
        for x0, x1 in [(104, 117), (26, 52), (39, 52)]:
            frame = rgb.copy()
            frame[:, x0:x1] = 0
            self.assertFalse(detector.detect(frame))

    def test_flying_suffix_template(self):
        # Both suffix and exact middle glyph can be verified without OCR.
        rgb = load_rgb(TIANDI / "dizhou_bottom.jpg")[798:819, 557:605]
        detector = Tiandi(sky=False)
        detector.engine = Mock(side_effect=AssertionError("di13 must avoid OCR"))
        self.assertEqual(detector.detect(rgb), [(6, 4, 39, 14)])
        self.assertEqual(detector.names, ["地周星"])

    def test_star_anchored_prefix_ocr(self):
        from mhxy.yacha import shadow_edges
        rgb = load_rgb(TIANDI / "flying_overlap.png")
        for text, confidence, expected in [("小有所成", .95, "地煞星"),
                                           ("小有所成", .74, None),
                                           ("普通名字", .99, None)]:
            detector = Tiandi(sky=False)
            detector.engine = Mock(side_effect=[([], None), ([(text, confidence)], None)])
            self.assertEqual(detector.identify(rgb, shadow_edges(rgb), 78, 18, 13), expected)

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

    def test_two_disha_with_overlap_and_right_clipping(self):
        rgb = load_rgb(TIANDI / "dixiong_edge.png")
        detector = Tiandi()
        for cut in (0, 5, 7):
            with self.subTest(cut=cut):
                hits = detector.detect(rgb[:, :rgb.shape[1]-cut])
                self.assertCountEqual(hits, [(77, 79, 48, 16), (737, 19, 47-cut, 16)])
                self.assertEqual(detector.names, ["地煞星", "地煞星"])
        self.assertFalse(Tiandi(earth=False).detect(rgb))
        # Once 星 is too short, the independent prefix still finds this target.
        self.assertCountEqual(detector.detect(rgb[:, :-8]), [(77, 79, 48, 16), (673, 19, 64, 16)])
        rgb[:, 673:737] = 0
        rgb[:, 737:753] = 0
        self.assertEqual(detector.detect(rgb), [(77, 79, 48, 16)])

    def test_prefix_without_any_star_name(self):
        detector = Tiandi(sky=False)
        detector.engine = Mock(return_value=([], None))
        for file, x, y, size in [("dikuang.jpg", 602, 537, 16),
                                  ("dizhou_bottom.jpg", 563, 802, 13),
                                  ("dixiong_edge.png", 737, 19, 16)]:
            with self.subTest(file=file):
                rgb = load_rgb(TIANDI / file)[y-4:y+size+3, x-4*size-6:x]
                self.assertEqual(detector.detect(rgb), [(6, 4, 4*size, size)])
                self.assertFalse(Tiandi(sky=False, earth=False).detect(rgb))

    def test_ocr_prefix_whitelist(self):
        from unittest.mock import patch
        rgb = np.zeros((30, 80, 3), dtype=np.uint8)
        with patch("mhxy.tiandi.yellow_labels", return_value=(rgb[:, :, 0], [(5, 4, 60, 16)])):
            for word in ("小有所成", "伏虎斩妖", "御风神行", "履水吐焰", "摄魂追魄", "其他名字"):
                detector = Tiandi(sky=False)
                detector.engine = Mock(return_value=([(word, .95)], None))
                self.assertEqual(bool(detector.detect(rgb)), word != "其他名字")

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

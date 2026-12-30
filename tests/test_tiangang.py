import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from mhxy.tiangang import Tiangang, templates

ROOT = Path(__file__).parent / "fixtures/tiandi"


def load(name):
    with Image.open(ROOT / name) as im:
        return np.array(im.convert("RGB"))


class TiangangTests(unittest.TestCase):
    def test_templates_and_holdout(self):
        detector = Tiangang()
        refs = templates(load("tianying.jpg"), load("tianxiong.jpg"))
        for key, ref in refs.items():
            np.testing.assert_array_equal(ref, detector.glyphs[key])
        for file, name, x, y in [
            ("tianying_tree.jpg", "天英星", 244, 262),
            ("tianying.jpg", "天英星", 429, 672),
            ("tianxiong.jpg", "天雄星", 215, 218),
            ("tianxiong_occluded.jpg", "天雄星", 266, 541),
        ]:
            with self.subTest(file=file):
                frame = load(file)
                self.assertEqual(detector.detect(frame), [(x, y, 39, 14)])
                self.assertEqual(detector.names, [name])
                shifted = np.roll(frame, (-33, 55), axis=(0, 1))
                self.assertEqual(detector.detect(shifted), [(x+55, y-33, 39, 14)])

    def test_unknown_middle_and_missing_anchor(self):
        detector = Tiangang()
        rgb = load("tianying.jpg")
        rgb[672:686, 442:455] = 100
        self.assertEqual(len(detector.detect(rgb)), 1)
        self.assertIn("待确认", detector.names[0])
        rgb[672:686, 455:468] = 100
        self.assertFalse(detector.detect(rgb))

    def test_other_npcs(self):
        detector = Tiangang()
        for path in [*ROOT.glob("{0B54*jpg"), *(ROOT.parent / "yacha").glob("*.jpg")]:
            self.assertFalse(detector.detect(load(path)))

    def test_separator_confirms_weak_tian_without_known_middle(self):
        detector = Tiangang()
        frame = load("tianying_tree.jpg")
        frame[262:276, 257:270] = 100
        self.assertEqual(detector.detect(frame), [(244, 262, 39, 14)])
        self.assertIn("待确认", detector.names[0])
        # A dot alone cannot trigger an alert, nor can the weak name alone.
        missing = frame.copy()
        missing[262:276, 244:283] = 100
        self.assertFalse(detector.detect(missing))
        frame[262:276, 283:295] = 100
        self.assertFalse(detector.detect(frame))

    def test_visible_and_obscured_separators_together(self):
        frame = np.vstack([load(name)[y-10:y+30, x-10:x+100]
                           for name, x, y in [("tianying_tree.jpg", 244, 262),
                                              ("tianxiong.jpg", 215, 218)]])
        detector = Tiangang()
        self.assertEqual(detector.detect(frame), [(10, 10, 39, 14), (10, 50, 39, 14)])

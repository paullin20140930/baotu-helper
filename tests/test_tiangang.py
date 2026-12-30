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

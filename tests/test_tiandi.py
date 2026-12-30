import unittest
from unittest.mock import Mock

import numpy as np

from mhxy.tiandi import Tiandi, classify
from tests.test_tiangang import ROOT, load


class TiandiTests(unittest.TestCase):
    def test_filters_and_tracking(self):
        earth = load(next(ROOT.glob("{0B54*jpg")))
        sky = load("tianying.jpg")
        detector = Tiandi()
        self.assertEqual(detector.detect(earth), [(538, 537, 112, 16)])
        self.assertEqual(detector.names, ["6星 · 地狂星"])
        self.assertEqual(detector.detect(np.roll(earth, -90, axis=1)), [(448, 537, 112, 16)])
        self.assertFalse(Tiandi(True, ()).detect(earth))
        self.assertFalse(Tiandi(False, (4, 5, 7)).detect(earth))
        only_earth = Tiandi(False, (6,))
        only_earth.engine = Mock(return_value=([], None))
        self.assertFalse(only_earth.detect(sky))
        combined = np.vstack([earth, np.pad(sky, ((0, 0), (0, earth.shape[1]-sky.shape[1]), (0, 0)))])
        self.assertEqual(len(detector.detect(combined)), 2)
        self.assertCountEqual(detector.names, ["天英星", "6星 · 地狂星"])

    def test_prefixes(self):
        for n, prefix in enumerate("初出茅庐 小有所成 伏虎斩妖 御风神行 履水吐焰 摄魂追魄 翻江搅海".split(), 1):
            self.assertEqual(classify(prefix+"地狂星", .90), (n, "地狂星"))
        self.assertEqual(classify("摄魏追魄地狂星", .85), (6, "地狂星"))
        for text in ("摄魂追魄", "未知难度地狂星", "翻江搅海天雄星"):
            self.assertIsNone(classify(text, .98))
        self.assertIsNone(classify("初出茅庐地狂星", .5))

    def test_other_levels_require_selected_prefix(self):
        rgb = load(next(ROOT.glob("{0B54*jpg")))
        rgb[535:554, 538:602] = 0
        rgb = rgb[530:560, 520:660]
        detector = Tiandi(False, (4,))
        detector.engine = Mock(return_value=([["御风神行地狂星", .91]], None))
        self.assertTrue(detector.detect(rgb))
        self.assertEqual(detector.names, ["4星 · 地狂星"])
        detector.engine.return_value = ([["履水吐焰地狂星", .91]], None)
        self.assertFalse(detector.detect(rgb))

    def test_all_levels_accepts_confirmed_disha_without_prefix(self):
        rgb = load(next(ROOT.glob("{0B54*jpg")))[530:560, 520:660]
        all_stars = Tiandi(False, range(1, 8))
        some = Tiandi(False, range(2, 8))
        for detector in (all_stars, some):
            detector.engine = Mock(return_value=([], None))
        rgb[:, :82] = 0
        for frame in (rgb, rgb[:, 75:]):
            self.assertEqual(len(all_stars.detect(frame)), 1)
            self.assertEqual(all_stars.names, ["地狂星（星级待确认）"])
            self.assertFalse(some.detect(frame))
        rgb[:, 82:100] = 0
        self.assertFalse(all_stars.detect(rgb))

    def test_small_suffix_requires_disha(self):
        detector = Tiandi(False, range(1, 8))
        rgb = load("tianying.jpg")
        detector.engine = Mock(return_value=([["天英星", .98]], None))
        self.assertFalse(detector.detect(rgb))
        detector.engine.return_value = ([["地狂星", .92]], None)
        self.assertTrue(detector.detect(rgb))
        self.assertIn("星级待确认", detector.names[0])

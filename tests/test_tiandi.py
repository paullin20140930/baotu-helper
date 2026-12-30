import unittest
from unittest.mock import Mock

import numpy as np

from mhxy.tiandi import Tiandi
from tests.test_tiangang import ROOT, load


class TiandiTests(unittest.TestCase):
    def test_filters_and_tracking(self):
        earth = load(next(ROOT.glob("{0B54*jpg")))
        sky = load("tianying.jpg")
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
        rgb = load(next(ROOT.glob("{0B54*jpg")))[530:560, 520:660]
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
        rgb = load("tianying.jpg")
        detector.engine = Mock(return_value=([["天英星", .98]], None))
        self.assertFalse(detector.detect(rgb))
        detector.engine.return_value = ([["地狂星", .92]], None)
        self.assertTrue(detector.detect(rgb))
        self.assertEqual(detector.names[0], "地狂星")

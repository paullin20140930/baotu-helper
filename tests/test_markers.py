import unittest

from mhxy.markers import Markers, bounds


class MarkerTests(unittest.TestCase):
    def test_pulses_follow_motion_without_restarting(self):
        tracker = Markers()
        for i in range(9):
            box = (100+i*5, 120, 50, 13)
            now = i*.12+.01
            tracker.update([box], [], now)
            self.assertEqual(tracker.visible(now+.02), [(box, "", i in (0, 2, 4))])

    def test_independent_occlusion_and_expiry(self):
        tracker = Markers()
        a, b = (100, 100, 50, 13), (400, 100, 50, 13)
        tracker.update([a, b], [], 0)
        tracker.update([b], [], .2)
        self.assertEqual(len(tracker.visible(.299)), 2)
        self.assertEqual(tracker.visible(.30), [(b, "", True)])
        self.assertFalse(tracker.visible(.51))

    def test_short_gap_keeps_phase(self):
        tracker = Markers()
        box = (200, 120, 50, 13)
        tracker.update([box], [], 0)
        tracker.update([], [], .05)
        tracker.update([box], [], .18)
        self.assertFalse(tracker.visible(.18)[0][2])

    def test_body_and_label_are_inside_client(self):
        for box, name, center in [((710,562,50,13), "", 735),
                                  ((429,672,39,14), "天英星", 468),
                                  ((538,537,112,16), "6星 · 地狂星", 594)]:
            left, top, right, bottom = bounds(box, name, (1024,768))
            self.assertLessEqual(left, min(box[0], center-30))
            self.assertGreaterEqual(right, max(box[0]+box[2], center+30))
            self.assertLess(top, box[1]-75)
            self.assertGreater(bottom, box[1]+box[3])
        self.assertEqual(bounds((0, 10, 50, 13), "", (52, 24)), (1, 1, 50, 22))

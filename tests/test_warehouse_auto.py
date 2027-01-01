import unittest
from unittest.mock import Mock, patch
from PIL import Image, ImageDraw

from mhxy.warehouse.automatic import AutoScan


def frame(page, occupied=True):
    image = Image.new("RGB", (253, 232), (181, 174, 208))
    draw = ImageDraw.Draw(image)
    draw.rectangle((14, 1, 120, 24), (page*10, 0, 0))
    if occupied:
        draw.rectangle((10, 40, 40, 70), "blue")
    return image


class AutomaticTests(unittest.TestCase):
    def setUp(self):
        self.scan = AutoScan()
        self.scan.capture = Mock()
        self.scan.guard = Mock()
        self.save = Mock()
        dll = patch("mhxy.warehouse.automatic.ctypes.windll", create=True)
        self.wheel = dll.start().user32.mouse_event
        self.addCleanup(dll.stop)

    def tick(self):
        return self.scan.tick(lambda im: im.getpixel((0, 0))[0]//10, self.save)

    def page(self, number, occupied=True):
        self.scan.capture.return_value = frame(number, occupied)
        self.assertIsNone(self.tick())
        return self.tick()

    def test_twenty_occupied_pages_and_stop(self):
        for page in range(1, 21):
            reason = self.page(page)
        self.assertTrue(reason)
        self.assertEqual([c.args[0] for c in self.save.call_args_list], list(range(1, 21)))
        self.assertEqual(len(self.scan.skipped), 0)
        self.assertEqual(self.wheel.call_count, 19)
        self.wheel.assert_called_with(0x0800, 0, 0, -120, 0)

    def test_stop_at_first_empty_page(self):
        self.page(1)
        reason = self.page(2, False)
        self.assertIn("第2页为空", reason)
        self.assertEqual(self.scan.skipped, {2})
        self.assertEqual(self.save.call_count, 2)
        self.assertEqual(self.wheel.call_count, 1)

    def test_first_page_empty_never_scrolls(self):
        self.assertIn("第1页为空", self.page(1, False))
        self.save.assert_called_once()
        self.wheel.assert_not_called()

    def test_ten_pages_retry_and_stop(self):
        for page in range(1, 11):
            self.page(page)
        for attempt in range(3):
            self.tick()
            self.scan.deadline = 0
            reason = self.tick()
            if attempt < 2:
                self.assertIsNone(reason)
        self.assertIn("停在10", reason)
        self.assertEqual(self.wheel.call_count, 12)
        self.assertEqual(self.save.call_count, 10)

    def test_unreadable_initial_page(self):
        self.scan.capture.return_value = frame(1)
        self.scan.tick(lambda im: None, self.save)
        self.scan.deadline = 0
        self.assertIn("无法识别", self.scan.tick(lambda im: None, self.save))
        self.wheel.assert_not_called()
        self.save.assert_not_called()

    def test_wrap_and_stop_on_revisit(self):
        for page in [19] + list(range(1, 20)):
            reason = self.page(page)
        self.assertTrue(reason)
        self.assertEqual(self.save.call_count, 19)
        self.assertEqual(self.wheel.call_count, 19)

    def test_unexpected_jump(self):
        self.page(2)
        self.assertIn("不连续", self.page(4))
        self.save.assert_called_once()
        self.wheel.assert_called_once()

    def test_lost_focus_after_save(self):
        self.scan.guard.side_effect = [None, RuntimeError("失焦")]
        with self.assertRaisesRegex(RuntimeError, "失焦"):
            self.page(1)
        self.wheel.assert_not_called()

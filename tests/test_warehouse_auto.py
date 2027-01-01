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
        self.read = Mock(side_effect=lambda im: im.getpixel((0, 0))[0]//10)
        dll = patch("mhxy.warehouse.automatic.ctypes.windll", create=True)
        self.wheel = dll.start().user32.mouse_event
        self.addCleanup(dll.stop)

    def tick(self):
        return self.scan.tick(self.read, self.save)

    def page(self, number, occupied=True):
        self.scan.tab = number
        self.scan.capture.return_value = frame(number, occupied)
        self.assertIsNone(self.tick())
        return self.tick()

    def test_twenty_occupied_pages_and_stop(self):
        for page in range(1, 21):
            reason = self.page(page)
        self.assertTrue(reason)
        self.assertEqual([c.args[0] for c in self.save.call_args_list], list(range(1, 21)))
        self.assertEqual(len(self.scan.skipped), 0)
        self.read.assert_called_once()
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

    def test_non_numeric_and_identical_names_after_start(self):
        self.page(6)
        self.read.side_effect = AssertionError("不应再次 OCR")
        for tab in [7, 8]:
            self.scan.tab = tab
            self.scan.capture.return_value = frame(6)
            self.tick()
            self.tick()
        self.assertEqual([c.args[0] for c in self.save.call_args_list], [6, 7, 8])

    def test_missing_tab_after_start_never_overwrites(self):
        self.page(1)
        self.scan.tab = None
        self.scan.capture.return_value = frame(2, False)
        self.tick()
        self.scan.deadline = 0
        self.assertIn("页签", self.tick())
        self.save.assert_called_once()
        self.read.assert_called_once()

    def test_wrap_is_not_a_forward_step(self):
        self.page(19)
        self.assertIn("不连续", self.page(1))
        self.save.assert_called_once()

    def test_selected_tab_in_both_rows(self):
        from mhxy.warehouse.automatic import selected_tab
        for i in (0, 6, 7, 9, 18, 19):
            panel = Image.new("RGB", (300, 275), "#404040")
            x, y = (21*i, 211) if i < 7 else (8+21*(i-7), 252)
            draw = ImageDraw.Draw(panel)
            draw.line((x, y, x+18, y), fill="#608096")
            self.assertEqual(selected_tab(panel, (0, 0)), i+1)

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

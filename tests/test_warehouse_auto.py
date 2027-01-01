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
        return self.scan.tick(self.save)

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
        self.tick()
        self.scan.deadline = 0
        self.assertIn("无法识别", self.tick())
        self.wheel.assert_not_called()
        self.save.assert_not_called()

    def test_first_tab_must_be_stable_and_overrides_label(self):
        self.scan.capture.return_value = frame(1)
        for page in (5, 9):
            self.scan.tab = page
            self.tick()
            self.save.assert_not_called()
        self.tick()
        self.assertEqual(self.save.call_args.args[0], 9)

    def test_non_numeric_and_identical_names_after_start(self):
        self.page(6)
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

    def test_wrap_is_not_a_forward_step(self):
        self.page(19)
        self.assertIn("不连续", self.page(1))
        self.save.assert_called_once()

    def test_selected_tab_in_both_rows(self):
        from mhxy.warehouse.recognition import selected_tab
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


class ManualTabTests(unittest.TestCase):
    @patch("mhxy.warehouse.desktop.ctypes.windll", create=True)
    @patch("mhxy.warehouse.desktop.identity", return_value="game")
    @patch("mhxy.warehouse.desktop.caption", return_value="角色")
    @patch("mhxy.warehouse.desktop.locate", return_value=(30, 90))
    @patch("mhxy.warehouse.desktop.capture_region")
    def test_identical_pages_and_ambiguous_selection(self, grab, locate, caption, identity, dll):
        from mhxy.warehouse.desktop import Warehouse
        warehouse = Warehouse.__new__(Warehouse)
        warehouse.bound = warehouse.previous = warehouse.saved = None
        warehouse.seen = set()
        warehouse.role = warehouse.progress = warehouse.status = Mock()
        warehouse.store = Mock()
        warehouse.refresh = warehouse.update_progress = Mock()
        dll.user32.GetForegroundWindow.return_value = 42
        panel = Image.new("RGB", (600, 400), "#404040")
        panel.paste(frame(1), (30, 60))

        def scan(*tabs):
            im = panel.copy()
            draw = ImageDraw.Draw(im)
            for n in tabs:
                x = 30 + 21*(n-1)
                draw.line((x, 301, x+18, 301), fill="#608096")
            grab.return_value = im
            warehouse.scan()

        scan(3)
        scan(3, 4)
        scan(3)
        warehouse.store.save.assert_not_called()
        scan(3)
        scan(3)
        scan(4)
        scan(4)
        scan()
        scan()
        self.assertEqual([c.args[1] for c in warehouse.store.save.call_args_list], [3, 4])

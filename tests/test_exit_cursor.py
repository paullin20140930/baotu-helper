import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from mhxy import game_exit as exit_ui


def frame(*tips):
    image = Image.new("RGB", (400, 300))
    draw = ImageDraw.Draw(image)
    for x, y in tips:
        draw.polygon([(x, y), (x+20, y+10), (x+23, y+20), (x+11, y+23)], "cyan")
        draw.ellipse((x+9, y+10, x+18, y+18), "gold")
    return image


class ExitCursorTests(unittest.TestCase):
    def test_recorded_exit_clicks(self):
        fixtures = Path(__file__).parent / "fixtures" / "game_exit"
        # Original window coordinates of the crop, excluding the account title bar.
        left, top = 295, 210
        for attempt in (1, 2, 3):
            with self.subTest(attempt=attempt), Image.open(fixtures / f"after_{attempt}.png") as image:
                button = exit_ui.exit_template_point(image)
                self.assertIsNotNone(button)
                self.assertEqual((left + button[0], top + button[1]), (345, 646))
                tip = exit_ui.exit_cursor_tip(image, button)
                self.assertIsNotNone(tip)
                self.assertEqual((left + tip[0], top + tip[1]), (337, 680))
                self.assertEqual((button[0] - tip[0], button[1] - tip[1]), (8, -34))

    def test_tip_requires_one_arrow(self):
        point = (100, 100)
        tip = (92, 134)
        self.assertIsNone(exit_ui.exit_cursor_tip(frame(), point))
        found = exit_ui.exit_cursor_tip(frame(tip), point)
        self.assertIsNotNone(found)
        self.assertLessEqual(max(abs(a-b) for a, b in zip(found, tip)), 2)
        self.assertIsNone(exit_ui.exit_cursor_tip(frame(tip, point), point))

    def test_exit_safe_area(self):
        center = (345, 646)
        for tip in ((334, 646), (329, 641), (361, 651)):
            self.assertTrue(exit_ui._inside_exit_button(tip, center))
        for tip in (None, (328, 646), (362, 646), (345, 640), (345, 652), (387, 661)):
            self.assertFalse(exit_ui._inside_exit_button(tip, center))

    def test_retry_requires_visual_confirmation(self):
        for aligned in (True, False):
            with self.subTest(aligned=aligned):
                self.check_retry(aligned)

    @patch.object(exit_ui.ctypes, "windll", create=True)
    @patch.object(exit_ui, "bounds", return_value=(0, 0, 400, 300))
    @patch.object(exit_ui.time, "sleep")
    @patch("PIL.ImageGrab.grab")
    @patch.object(exit_ui, "exit_template_point")
    def check_retry(self, aligned, template, grab, sleep, bounds, dll):
        user = dll.user32
        user.WindowFromPoint.return_value = 44
        user.GetForegroundWindow.return_value = user.GetAncestor.return_value = 22
        user.GetAsyncKeyState.return_value = 0
        user.IsIconic.return_value = False

        def cursor(ptr):
            ptr._obj.x, ptr._obj.y = user.SetCursorPos.call_args[0]
            return True

        user.GetCursorPos.side_effect = cursor
        point = (100, 100)
        missed = frame((92, 134))
        patch_image = Image.new("RGB", (30, 10))
        template.side_effect = [point, point, point, None]
        grab.side_effect = [frame(), patch_image, missed, missed, patch_image,
                            frame((89, 100)) if aligned else missed, frame()]
        self.assertEqual(exit_ui.confirm(22, "game", lambda h: "game", None, Mock()), aligned)
        self.assertEqual(user.mouse_event.call_count, 4 if aligned else 2)
        moves = [call[0] for call in user.SetCursorPos.call_args_list]
        self.assertEqual(moves[0], point)
        self.assertEqual(len(moves), 2)
        x, y = moves[1]
        self.assertLessEqual(abs(x-108), 2)
        self.assertLessEqual(abs(y-66), 2)

    @patch.object(exit_ui.ctypes, "windll", create=True)
    @patch.object(exit_ui, "bounds", return_value=(0, 0, 400, 300))
    @patch.object(exit_ui.time, "sleep")
    @patch("PIL.ImageGrab.grab")
    @patch.object(exit_ui, "exit_template_point", return_value=(100, 100))
    def test_first_click_precedes_cursor_check(self, template, grab, sleep, bounds, dll):
        user = dll.user32
        user.WindowFromPoint.return_value = 44
        user.GetForegroundWindow.return_value = user.GetAncestor.return_value = 22
        user.GetAsyncKeyState.return_value = 0
        user.IsIconic.return_value = False

        def cursor(ptr):
            ptr._obj.x = ptr._obj.y = 100
            return True

        user.GetCursorPos.side_effect = cursor
        # Win7 log 13:03:25: a tip 23 px left and 66 px down used to
        # prevent even the initial click. It must still block unsafe retries.
        for tip in ((77, 166), None):
            with self.subTest(tip=tip):
                user.reset_mock()
                image = frame(tip) if tip else frame()
                grab.side_effect = lambda bbox, all_screens: image.crop(bbox)
                debug = Mock()
                with patch.object(exit_ui, "exit_cursor_tip", wraps=exit_ui.exit_cursor_tip) as detect:
                    user.mouse_event.side_effect = lambda *args: detect.assert_not_called()
                    self.assertFalse(exit_ui.confirm(22, "game", lambda h: "game", None, debug))
                    detect.assert_called_once()
                user.SetCursorPos.assert_called_once_with(100, 100)
                self.assertEqual([c.args[0] for c in user.mouse_event.call_args_list], [2, 4])
                if tip:
                    self.assertTrue(any("偏差过大" in c.args[1] for c in debug.record.call_args_list))

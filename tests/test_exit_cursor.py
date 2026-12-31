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
        for aligned in (True, False, None):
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
        grab.side_effect = [frame(), patch_image, missed,
                            missed if aligned is None else frame(point),
                            frame(point), frame(point), frame(point).crop((85, 95, 115, 105)),
                            frame((89, 100)) if aligned else missed, frame()]
        self.assertEqual(exit_ui.confirm(22, "game", lambda h: "game", None, Mock()), bool(aligned))
        self.assertEqual(user.mouse_event.call_count, 4 if aligned else (0 if aligned is None else 2))
        moves = [call[0] for call in user.SetCursorPos.call_args_list]
        self.assertEqual(moves[0], point)
        self.assertEqual(len(moves), 2 if aligned is None else 3)
        x, y = moves[1]
        self.assertLessEqual(abs(x-108), 2)
        self.assertLessEqual(abs(y-66), 2)

    @patch.object(exit_ui, "bounds", return_value=(0, 0, 400, 300))
    @patch.object(exit_ui.time, "sleep")
    @patch("PIL.ImageGrab.grab")
    def test_first_click_needs_visible_tip(self, grab, sleep, bounds):
        for tip in (None, (100, 100)):
            user = Mock()
            user.WindowFromPoint.return_value = 44
            user.GetForegroundWindow.return_value = user.GetAncestor.return_value = 22
            user.GetAsyncKeyState.return_value = 0

            def cursor(ptr):
                ptr._obj.x = ptr._obj.y = 100
                return True

            user.GetCursorPos.side_effect = cursor
            grab.return_value = frame(tip) if tip else frame()
            clicked = exit_ui.click_button(user, 22, "game", lambda h: "game",
                                           bounds.return_value, (100, 100), exit_click=True)
            self.assertEqual(clicked, bool(tip))
            user.SetCursorPos.assert_called_once_with(100, 100)
            self.assertEqual(user.mouse_event.call_count, 2 if tip else 0)

    @patch.object(exit_ui, "bounds", return_value=(0, 0, 400, 300))
    @patch.object(exit_ui.time, "sleep")
    @patch("PIL.ImageGrab.grab")
    @patch.object(exit_ui, "exit_template_point")
    def test_missing_cursor_fallback(self, template, grab, sleep, bounds):
        point = (100, 100)
        patch_image = Image.new("RGB", (30, 10))
        for case in ("late", "missing", "changed", "gone", "corrected", "retry"):
            with self.subTest(case=case):
                user = Mock()
                user.WindowFromPoint.return_value = 44
                user.GetForegroundWindow.return_value = user.GetAncestor.return_value = 22
                user.GetAsyncKeyState.return_value = 0

                def cursor(ptr):
                    ptr._obj.x, ptr._obj.y = user.SetCursorPos.call_args.args
                    return True

                user.GetCursorPos.side_effect = cursor
                template.return_value = None if case == "gone" else point
                samples = [frame()] * 3
                if case == "late":
                    samples[1] = frame(point)
                if case == "corrected":
                    samples.insert(0, frame((92, 134)))
                current = Image.new("RGB", (30, 10), "red") if case == "changed" else patch_image
                grab.side_effect = samples + [frame(), current]
                missed = []
                clicked = exit_ui.click_button(
                    user, 22, "game", lambda h: "game", bounds.return_value, point,
                    exit_click=True, original_patch=patch_image, missed_cursor=missed.append,
                    correction=(0, 0) if case == "retry" else None)
                self.assertEqual(clicked, case in ("late", "missing"))
                self.assertEqual(user.mouse_event.call_count, 2 if clicked else 0)
                self.assertEqual(len(missed), 0 if case == "late" else 1)

    @patch.object(exit_ui.ctypes, "windll", create=True)
    @patch.object(exit_ui, "bounds", return_value=(0, 0, 400, 300))
    @patch.object(exit_ui.time, "sleep")
    @patch("PIL.ImageGrab.grab")
    @patch.object(exit_ui, "exit_template_point", return_value=(100, 100))
    def test_missing_cursor_never_repeats_legacy_click(self, template, grab, sleep, bounds, dll):
        user = dll.user32
        user.WindowFromPoint.return_value = 44
        user.GetForegroundWindow.return_value = user.GetAncestor.return_value = 22
        user.GetAsyncKeyState.return_value = 0
        user.IsIconic.return_value = False

        def cursor(ptr):
            ptr._obj.x = ptr._obj.y = 100
            return True

        user.GetCursorPos.side_effect = cursor
        grab.side_effect = lambda bbox, all_screens: frame().crop(bbox)
        debug = Mock()
        self.assertFalse(exit_ui.confirm(22, "game", lambda h: "game", None, debug))
        self.assertEqual(user.mouse_event.call_count, 2)
        self.assertTrue(any("cursor_missing" in c.args[1] for c in debug.snapshot.call_args_list))

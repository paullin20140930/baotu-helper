import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
import tempfile
from pathlib import Path

from mhxy.floating import Floating, Hold, valid_position
from mhxy.ui_state import UIState


class FloatingTests(unittest.TestCase):
    def test_threshold_repeat_and_rearm(self):
        hold = Hold()
        self.assertFalse(hold.update(True, True, 0))
        self.assertFalse(hold.update(True, True, .99))
        self.assertTrue(hold.update(True, True, 1))
        self.assertFalse(hold.update(True, True, 4))
        self.assertFalse(hold.update(False, True, 5))
        self.assertFalse(hold.update(True, True, 6))
        self.assertTrue(hold.update(True, True, 7))

    def test_cancel_and_navigation_require_release(self):
        hold = Hold()
        hold.update(True, True, 0)
        hold.update(True, False, .5)
        self.assertFalse(hold.update(True, True, 2))
        hold.update(False, True, 3)
        hold.update(True, True, 4)
        self.assertTrue(hold.update(True, True, 5))

    def test_click_vs_drag(self):
        floating = Floating.__new__(Floating)
        floating.window = Mock()
        floating.window.winfo_x.return_value = 80
        floating.window.winfo_y.return_value = 10
        floating.app = SimpleNamespace(ui_state=Mock())
        callbacks = {}
        toggle = Mock()
        with patch("mhxy.floating.tk.Label") as label:
            label.return_value.bind.side_effect = callbacks.__setitem__
            floating.row(toggle)
        start = SimpleNamespace(x_root=100, y_root=40)
        end = SimpleNamespace(x_root=70, y_root=65)
        callbacks["<ButtonPress-1>"](start)
        callbacks["<B1-Motion>"](end)
        floating.window.geometry.assert_called_with("+50+35")
        callbacks["<ButtonRelease-1>"](end)
        self.assertEqual(floating.position(), [50, 35])
        floating.app.ui_state.save.assert_called_once()
        toggle.assert_not_called()
        callbacks["<ButtonPress-1>"](start)
        callbacks["<ButtonRelease-1>"](start)
        toggle.assert_called_once()
        floating.app.ui_state.save.assert_called_once()

    def test_position_roundtrip_through_ui_state(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            state = UIState(path)
            floating = Floating.__new__(Floating)
            floating.window = Mock()
            floating.window.winfo_screenwidth.return_value = 1920
            floating.window.winfo_screenheight.return_value = 1080
            state.register("floating.position", floating.position,
                           floating.set_position, floating.accepts)
            self.assertIsNone(floating.position())
            floating.set_position([320, 180])
            floating.window.geometry.assert_called_with("+320+180")
            state.save()

            restored = Floating.__new__(Floating)
            restored.window = Mock()
            restored.window.winfo_screenwidth.return_value = 1920
            restored.window.winfo_screenheight.return_value = 1080
            again = UIState(path)
            again.register("floating.position", restored.position,
                           restored.set_position, restored.accepts)
            self.assertEqual(restored.position(), [320, 180])
            restored.window.geometry.assert_called_with("+320+180")

    def test_position_validation(self):
        self.assertTrue(valid_position([320, 180]))
        for value in (None, "320,180", (320, 180), [True, 180], [320], [320, 180, 1], [40000, 0]):
            self.assertFalse(valid_position(value))
        floating = Floating.__new__(Floating)
        floating.window = Mock()
        floating.window.winfo_screenwidth.return_value = 1920
        floating.window.winfo_screenheight.return_value = 1080
        with patch("mhxy.floating.sys.platform", "darwin"):
            self.assertTrue(floating.accepts([1896, 100]))
            self.assertFalse(floating.accepts([1897, 100]))
            self.assertFalse(floating.accepts([2000, 100]))

    @patch("mhxy.floating.ctypes.windll", create=True)
    def test_position_on_left_monitor(self, dll):
        floating = Floating.__new__(Floating)
        floating.window = Mock()
        metrics = {76: -1920, 77: 0, 78: 3840, 79: 1080}
        dll.user32.GetSystemMetrics.side_effect = metrics.__getitem__
        with patch("mhxy.floating.sys.platform", "win32"):
            self.assertTrue(floating.accepts([-1900, 200]))
            self.assertFalse(floating.accepts([-1921, 200]))
        floating.set_position([-1900, 200])
        floating.window.geometry.assert_called_with("+-1900+200")

    @patch("mhxy.floating.ctypes.windll", create=True)
    def test_ahk_hold_only_toggles_active_market(self, dll):
        floating = Floating.__new__(Floating)
        floating.hold = Hold()
        floating.window = Mock()
        floating.window.grab_current.return_value = None
        market, hot = Mock(), Mock(hwnd=123)
        floating.app = SimpleNamespace(active="摆摊", pages={"摆摊": (None, market)})
        user = dll.user32
        user.GetAsyncKeyState.return_value = 0
        user.RemovePropW.return_value = 1
        floating.check_escape(hot, market)
        market.toggle_watch.assert_called_once()
        hot.switch.assert_not_called()
        floating.app.active = "首页"
        floating.check_escape(hot, None)
        market.toggle_watch.assert_called_once()

    @patch("mhxy.floating.sys.platform", "darwin")
    def test_notice_expires_without_hotkeys(self):
        f = Floating.__new__(Floating)
        f.last = None
        f.key_status = Mock()
        f.window, f.hot, f.market, f.yacha, f.notice, f.spawn = (Mock() for _ in range(6))
        page = SimpleNamespace(target=(1, 2), area=(0, 0, 1024, 768),
                               notice_text="22:31  花果山", notice_until=130)
        f.app = SimpleNamespace(active="梦魇夜叉", pages={"梦魇夜叉": (None, page)},
                                hotkeys_running=lambda: False, root=Mock())
        f.app.spawns = SimpleNamespace(display=lambda: "妖王 · 小西天")
        with patch("mhxy.floating.time.monotonic", return_value=129):
            f.refresh()
        f.notice.pack.assert_called_once()
        self.assertEqual(f.notice.configure.call_args.kwargs["text"], page.notice_text)
        with patch("mhxy.floating.time.monotonic", return_value=130):
            f.refresh()
        self.assertIsNone(f.last[3])
        f.spawn.pack.assert_called()
        f.notice.pack.assert_called_once()
        f.app.active = "首页"
        f.refresh()
        f.window.withdraw.assert_not_called()
        f.app.spawns.display = lambda: ""
        f.refresh()
        f.window.withdraw.assert_called_once()

    @patch("mhxy.floating.sys.platform", "darwin")
    def test_status_only_without_scene_monitor(self):
        f = Floating.__new__(Floating)
        f.last = None
        f.window, f.hot, f.market, f.yacha, f.notice, f.spawn, f.key_status = (Mock() for _ in range(7))
        page = SimpleNamespace(target=None, keys=SimpleNamespace(text="夜叉状态"))
        f.app = SimpleNamespace(active="梦魇夜叉", pages={"梦魇夜叉": (None, page)},
                                hotkeys_running=lambda: False, root=Mock(),
                                spawns=SimpleNamespace(display=lambda: ""))
        f.refresh()
        f.key_status.pack.assert_called_once()
        self.assertEqual(f.key_status.configure.call_args.kwargs["text"], "夜叉状态")
        f.yacha.pack.assert_not_called()
        page.keys.text = None
        f.refresh()
        f.window.withdraw.assert_called_once()

    @patch("mhxy.floating.sys.platform", "darwin")
    def test_bound_monitor_status_visible_on_home_after_stop(self):
        f = Floating.__new__(Floating)
        f.last = None
        f.window, f.hot, f.market, f.yacha, f.notice, f.spawn, f.key_status = (Mock() for _ in range(7))
        page = SimpleNamespace(mode="天地", target=(1, 2), area=(0, 0, 1024, 768))
        control = SimpleNamespace(display_page=lambda: page, shortcut="Shift+S")
        spawns = SimpleNamespace(display=lambda: "", suspended=False)
        f.app = SimpleNamespace(active="首页", pages={}, hotkeys_running=lambda: False,
                                root=Mock(), monitor_control=control, spawns=spawns)
        f.refresh()
        self.assertIn("天地监控已开启", f.yacha.configure.call_args.kwargs["text"])
        page.target = None
        spawns.suspended = True
        f.refresh()
        self.assertIn("天地监控已停止", f.yacha.configure.call_args.kwargs["text"])
        self.assertIn("系统公告已暂停", f.yacha.configure.call_args.kwargs["text"])
        f.window.withdraw.assert_not_called()

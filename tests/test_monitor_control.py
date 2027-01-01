"""Headless tests for the window-bound monitor master switch."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from mhxy import monitor_control as mc
from mhxy import spawn_ui
from mhxy import yacha_desktop
from mhxy.ui_state import UIState
from mhxy.yacha_status import DEFAULTS, StatusKeys

FIRST = (101, 11)
SECOND = (102, 22)


class MonitorControlTests(unittest.TestCase):
    def setUp(self):
        self.app = SimpleNamespace(pages={}, active="首页", root=Mock())
        self.focus = Mock(return_value=FIRST)
        self.valid = Mock(return_value=True)
        with patch.object(mc, "load_rows", return_value=DEFAULTS):
            self.control = mc.MonitorControl(self.app, self.focus, self.valid)
        self.night = SimpleNamespace(mode="梦魇夜叉", toggle=Mock())
        self.sky = SimpleNamespace(mode="天地", toggle=Mock())

    def bind(self, page, target):
        with patch.object(self.control, "ensure_listener"):
            self.control.bind(page, target)

    @patch.object(mc.ctypes, "windll", create=True)
    def test_exact_physical_chord_and_rearm(self, dll):
        self.bind(self.night, FIRST)
        pressed = {0x10}
        dll.user32.GetAsyncKeyState.side_effect = lambda vk: 0x8000 if vk in pressed else 0
        data = SimpleNamespace(vkCode=ord("S"), flags=0)
        # Ignore injection, bare S, a different window and extra modifiers.
        self.control.handle(0x100, SimpleNamespace(vkCode=ord("S"), flags=0x10))
        pressed.clear()
        self.control.handle(0x100, data)
        self.control.handle(0x101, data)
        pressed.update((0x11, 0x10))
        self.control.handle(0x100, data)
        self.control.handle(0x101, data)
        pressed.discard(0x11)
        self.focus.return_value = SECOND
        self.control.handle(0x100, data)
        self.control.handle(0x101, data)
        self.assertTrue(self.control.events.empty())
        self.focus.return_value = FIRST
        with patch.object(mc, "text_focus", return_value=True):
            self.control.handle(0x100, data)
            self.control.handle(0x101, data)
        self.assertTrue(self.control.events.empty())
        self.control.handle(0x100, data)
        self.control.handle(0x100, data)  # autorepeat must not toggle twice
        self.assertEqual(self.control.events.qsize(), 1)
        self.control.handle(0x101, data)
        self.control.handle(0x100, data)
        self.assertEqual(self.control.events.qsize(), 2)
        self.night.toggle.assert_not_called()  # hook never calls Tk

    def test_revalidate_foreground_pid_and_configuration(self):
        self.bind(self.night, FIRST)
        for target in (SECOND, (FIRST[0], 999)):
            self.control.dispatch(target, self.control.chord)
        self.valid.return_value = False
        self.control.dispatch(FIRST, self.control.chord)
        self.valid.return_value = True
        self.control.dispatch(FIRST, mc.parse_shortcut("Ctrl+Y"))
        self.night.toggle.assert_not_called()
        self.control.dispatch(FIRST, self.control.chord)
        self.night.toggle.assert_called_once_with(bound_target=FIRST)

    def test_two_modes_pick_matching_active_or_recent(self):
        self.bind(self.night, FIRST)
        self.bind(self.sky, SECOND)
        self.app.active = "天地"
        self.control.dispatch(FIRST, self.control.chord)
        self.night.toggle.assert_called_once_with(bound_target=FIRST)
        self.sky.toggle.assert_not_called()
        # Both now bind the same window: active mode wins, then last used.
        self.bind(self.sky, FIRST)
        self.app.active = "梦魇夜叉"
        self.control.dispatch(FIRST, self.control.chord)
        self.assertEqual(self.night.toggle.call_count, 2)
        self.app.active = "首页"
        self.control.dispatch(FIRST, self.control.chord)
        self.assertEqual(self.night.toggle.call_count, 3)
        self.sky.toggle.assert_not_called()
        # Rebinding a mode removes the old target for that mode.
        self.bind(self.night, SECOND)
        self.focus.return_value = SECOND
        self.control.dispatch(SECOND, self.control.chord)
        self.night.toggle.assert_called_with(bound_target=SECOND)

    def test_binding_kept_after_page_stops(self):
        self.bind(self.night, FIRST)
        self.night.target = None
        self.night.stop_event = None
        self.assertIs(self.control.display_page(), self.night)
        self.control.dispatch(FIRST, self.control.chord)
        self.night.toggle.assert_called_once_with(bound_target=FIRST)

    def test_custom_shortcut_persists_and_rejects_reserved(self):
        with patch.object(mc, "load_rows", return_value=DEFAULTS), TemporaryDirectory() as directory:
            path = Path(directory) / "ui_state.json"
            state = UIState(path)
            state.register("monitor.shortcut", lambda: self.control.shortcut,
                           self.control.set_shortcut, mc.valid_shortcut)
            self.control.set_shortcut(" ctrl + shift + y ")
            state.save()
            fresh = mc.MonitorControl(self.app, self.focus, self.valid)
            UIState(path).register("monitor.shortcut", lambda: fresh.shortcut,
                                   fresh.set_shortcut, mc.valid_shortcut)
            self.assertEqual(fresh.shortcut, "Ctrl+Shift+Y")
            for bad in ("S", "Alt+S", "Ctrl+F1", "Ctrl+Ctrl+S", "Ctrl+Alt+S"):
                with self.assertRaises(ValueError):
                    fresh.set_shortcut(bad)
            with patch.object(mc, "load_rows", return_value=(("Shift+S", "正常"), ("Alt+F2", "夜叉"))):
                reserved = mc.MonitorControl(self.app, self.focus, self.valid)
                self.assertNotEqual(reserved.shortcut, mc.DEFAULT)
                with self.assertRaises(ValueError):
                    reserved.set_shortcut(mc.DEFAULT)

    @patch.object(mc.sys, "platform", "win32")
    def test_only_one_passive_hook_for_two_bindings(self):
        keyboard = Mock()
        with patch.dict("sys.modules", pynput=SimpleNamespace(keyboard=keyboard)):
            self.control.bind(self.night, FIRST)
            self.control.bind(self.sky, SECOND)
        keyboard.Listener.assert_called_once_with(win32_event_filter=self.control.handle, suppress=False)
        keyboard.Listener.return_value.start.assert_called_once()
        self.control.close()
        keyboard.Listener.return_value.stop.assert_called_once()

    def test_close_cancels_listener_and_binding(self):
        self.bind(self.night, FIRST)
        listener = self.control.listener = Mock()
        self.control.timer = "after"
        self.control.close()
        listener.stop.assert_called_once()
        self.app.root.after_cancel.assert_called_once_with("after")
        self.assertFalse(self.control.targets)

    def test_status_shortcut_cannot_duplicate_master(self):
        status = StatusKeys(self.focus, reserved=lambda: self.control.chord)
        with self.assertRaises(ValueError):
            status.save([("Shift+S", "正常"), ("Alt+F2", "夜叉")])


def make_spawns(selected):
    alerts = spawn_ui.SpawnAlerts.__new__(spawn_ui.SpawnAlerts)
    alerts.root, alerts.status = Mock(), Mock()
    alerts.stop = Event()
    alerts.suspended = False
    alerts.history = ["历史公告"]
    alerts.latest = {spawn_ui.KING: (999, "已显示公告")}
    alerts.flags = {}
    for kind, _ in spawn_ui.OPTIONS:
        flag = Mock()
        flag.get.return_value = kind in selected
        alerts.flags[kind] = flag
    return alerts


class CoupledMonitorTests(unittest.TestCase):
    def page(self, mode, spawns, chat=False):
        page = yacha_desktop.Yacha.__new__(yacha_desktop.Yacha)
        page.mode, page.spawns = mode, spawns
        page.monitor_control = Mock()
        page.frame, page.start, page.status, page.file, page.preview = (Mock() for _ in range(5))
        page.options = [Mock(), Mock()]
        page.chat = Mock()
        page.chat.get.return_value = chat
        page.notice_until = 0
        page.notice_text = ""
        page.target = page.stop_event = page.timer = page.overlay = None
        if mode == "梦魇夜叉":
            page.keys = Mock()
            page.manual, page.bind_button = Mock(), Mock()
            page.attach_status = Mock()
        page.poll = Mock()
        return page

    @patch.object(yacha_desktop.sys, "platform", "win32")
    @patch.object(yacha_desktop, "game_target", return_value=True)
    @patch.object(yacha_desktop, "Thread")
    @patch.object(spawn_ui, "Thread")
    def test_both_modes_stop_resume_selected_announcements(self, spawn_thread, thread, target):
        for mode, chat in (("梦魇夜叉", True), ("梦魇夜叉", False), ("天地", False)):
            with self.subTest(mode=mode):
                thread.reset_mock()
                spawn_thread.reset_mock()
                alerts = make_spawns({spawn_ui.KING, spawn_ui.STAR})
                page = self.page(mode, alerts, chat)
                original_notice_event = alerts.stop
                page.toggle(bound_target=FIRST)
                scene_stop, scene = page.stop_event, page.scene
                self.assertEqual(page.target, FIRST)
                self.assertFalse(scene_stop.is_set())
                self.assertFalse(original_notice_event.is_set())
                self.assertEqual(thread.call_count, 2 if chat else 1)
                self.assertFalse(spawn_thread.called)  # no duplicate announcement worker
                page.toggle(bound_target=FIRST)
                self.assertTrue(scene_stop.is_set())
                if scene:
                    self.assertTrue(scene.wake.is_set())
                self.assertTrue(original_notice_event.is_set())
                self.assertIsNone(page.target)
                self.assertTrue(alerts.suspended)
                self.assertTrue(alerts.flags[spawn_ui.KING].get())
                self.assertTrue(alerts.flags[spawn_ui.STAR].get())
                self.assertFalse(alerts.flags[spawn_ui.DISHA].get())
                self.assertEqual(alerts.history, ["历史公告"])
                self.assertEqual(alerts.latest, {})
                # Toggling does not clear or persist a different selection.
                for flag in alerts.flags.values():
                    flag.set.assert_not_called()
                page.toggle(bound_target=FIRST)
                self.assertEqual(page.target, FIRST)
                self.assertIsNot(page.stop_event, scene_stop)
                self.assertFalse(page.stop_event.is_set())
                self.assertIsNot(alerts.stop, original_notice_event)
                self.assertFalse(alerts.stop.is_set())
                self.assertFalse(alerts.suspended)
                self.assertEqual(spawn_thread.call_args.kwargs["args"][2],
                                 {spawn_ui.KING, spawn_ui.STAR})
                self.assertEqual(thread.call_count, 4 if chat else 2)
                page.monitor_control.bind.assert_called_with(page, FIRST)

    @patch.object(spawn_ui, "Thread")
    def test_pause_keeps_flags_and_changes_do_not_restart(self, thread):
        alerts = make_spawns({spawn_ui.KING})
        old = alerts.stop
        alerts.suspend()
        self.assertTrue(old.is_set())
        alerts.flags[spawn_ui.STAR].get.return_value = True
        alerts.flags[spawn_ui.KING].get.return_value = False
        alerts.change()
        self.assertTrue(alerts.suspended)
        thread.assert_not_called()
        alerts.resume()
        self.assertEqual(thread.call_args.kwargs["args"][2], {spawn_ui.STAR})
        self.assertFalse(alerts.suspended)

    @patch.object(spawn_ui, "Thread")
    def test_no_unselected_announcement_is_turned_on(self, thread):
        alerts = make_spawns(set())
        alerts.suspend()
        self.assertFalse(alerts.suspended)
        alerts.resume()
        thread.assert_not_called()

    @patch.object(yacha_desktop, "game_target", return_value=True)
    def test_shortcut_does_not_interrupt_screenshot_or_countdown(self, target):
        page = self.page("天地", make_spawns({spawn_ui.KING}))
        page.stop_event = Event()
        page.target = None
        page.stop_monitor = Mock()
        page.toggle(bound_target=FIRST)
        page.stop_monitor.assert_not_called()
        self.assertFalse(page.spawns.stop.is_set())

    @patch.object(yacha_desktop, "game_target", return_value=False)
    @patch.object(yacha_desktop, "Thread")
    def test_invalid_target_cannot_start_monitor_or_resume_announcements(self, thread, target):
        page = self.page("天地", make_spawns({spawn_ui.STAR}))
        page.spawns.suspend()
        page.countdown(0, None, FIRST)
        self.assertTrue(page.spawns.suspended)
        self.assertIsNone(page.stop_event)
        thread.assert_not_called()

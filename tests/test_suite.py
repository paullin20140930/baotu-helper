import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from mhxy.baotu.desktop import Treasure, command_for, physical_key
from mhxy.desktop import Assistant, Hotkeys


class SuiteTests(unittest.TestCase):
    def test_treasure_commands(self):
        keyboard = SimpleNamespace(Key=SimpleNamespace(esc=object(), space=object()))
        self.assertEqual(command_for(keyboard.Key.esc, keyboard), "finish")
        self.assertEqual(command_for(keyboard.Key.space, keyboard), "skip")
        with patch("mhxy.baotu.desktop.is_scan_key", return_value=True):
            self.assertEqual(command_for(SimpleNamespace(char="S"), keyboard), "scan")
        self.assertIsNone(command_for(SimpleNamespace(char="1"), keyboard))

    def test_return_home_stops_hook_and_invalidates_queued_keys(self):
        treasure = Treasure.__new__(Treasure)
        listener = Mock()
        treasure.listener, treasure.generation = listener, 3
        treasure.editing, treasure.busy = False, True
        treasure.status, treasure.start_button = Mock(), Mock()
        self.assertFalse(treasure.leave())
        treasure.busy = False
        self.assertTrue(treasure.leave())
        listener.stop.assert_called_once()
        self.assertEqual(treasure.generation, 4)
        self.assertIsNone(treasure.listener)

    def test_stopping_shortcuts_only_stops_owned_process(self):
        page = Hotkeys.__new__(Hotkeys)
        proc = Mock()
        page.proc, page.hwnd, page.timer = proc, None, None
        page.status, page.toggle = Mock(), Mock()
        self.assertTrue(page.stop())
        proc.wait.assert_called_once()
        self.assertIsNone(page.proc)

    def test_hotkeys_survive_home_and_treasure_until_exit(self):
        app = Assistant.__new__(Assistant)
        app.updates = SimpleNamespace(installing=False)
        hotkeys = Hotkeys.__new__(Hotkeys)
        hotkeys.proc = Mock()
        hotkeys.stop = Mock()
        app.root, app.nav = Mock(), Mock()
        app.ui_state, app.monitor_control = Mock(), Mock()
        treasure = Mock(busy=False, editing=False, scanner=None)
        app.pages = {"快捷键": (Mock(), hotkeys), "首页": (Mock(), None),
                     "打图": (Mock(), treasure)}
        app.active = "快捷键"
        app.show("首页")
        app.show("打图")
        self.assertTrue(app.hotkeys_running())
        hotkeys.stop.assert_not_called()
        app.close()
        hotkeys.stop.assert_called_once()
        app.monitor_control.close.assert_called_once()
        app.root.destroy.assert_called_once()

    def test_direct_navigation_preserves_current_page_if_blocked(self):
        app = Assistant.__new__(Assistant)
        app.nav = Mock()
        old, new = Mock(), Mock()
        app.pages = {"梦魇夜叉": (Mock(), old), "装备": (Mock(), new)}
        app.active = "梦魇夜叉"
        app.show("梦魇夜叉")
        old.leave.assert_not_called()
        old.leave.return_value = False
        app.show("装备")
        self.assertEqual(app.active, "梦魇夜叉")
        app.nav.select.assert_not_called()
        new.enter.assert_not_called()
        old.leave.return_value = True
        app.show("装备")
        app.nav.select.assert_called_once_with("装备")
        app.pages["梦魇夜叉"][0].pack_forget.assert_called_once()
        new.enter.assert_called_once()
        self.assertEqual(app.active, "装备")

    def test_macro_cannot_finish_scan(self):
        keyboard = SimpleNamespace(Key=SimpleNamespace(esc=object(), space=object()))
        self.assertIsNone(command_for(keyboard.Key.esc, keyboard, True))
        self.assertEqual(command_for(SimpleNamespace(char="q"), keyboard, True), "finish")
        for flags in (0x10, 0x20, 0x30):
            self.assertFalse(physical_key(0, SimpleNamespace(flags=flags)))
        self.assertTrue(physical_key(0, SimpleNamespace(flags=0)))

    def test_navigation_preserves_cached_market(self):
        app = Assistant.__new__(Assistant)
        home, market = Mock(), Mock()
        app.pages = {"首页": (home, None), "摆摊": (market, object())}
        app.nav = Mock()
        app.active = "首页"
        app.show("摆摊")
        app.show("首页")
        app.show("摆摊")
        self.assertEqual(market.pack.call_count, 2)
        market.pack_forget.assert_called_once()

    @patch("mhxy.update.detach")
    @patch("mhxy.desktop.messagebox.showinfo")
    def test_update_waits_for_market_save(self, ask, detach):
        app = Assistant.__new__(Assistant)
        app.updates = SimpleNamespace(installing=False)
        app.pages = {"摆摊": (Mock(), Mock(busy=True, scans={"a": []}))}
        app.root = Mock()
        self.assertFalse(app.close("work"))
        ask.assert_called_once()
        detach.assert_not_called()
        app.root.destroy.assert_not_called()

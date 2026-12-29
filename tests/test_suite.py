import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from mhxy.baotu.desktop import Treasure, command_for
from mhxy.desktop import Assistant, Hotkeys


class SuiteTests(unittest.TestCase):
    def test_treasure_commands(self):
        keyboard = SimpleNamespace(Key=SimpleNamespace(esc=object(), space=object()))
        self.assertEqual(command_for(keyboard.Key.esc, keyboard), "finish")
        self.assertEqual(command_for(keyboard.Key.space, keyboard), "skip")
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
        self.assertTrue(page.leave())
        proc.wait.assert_called_once()
        self.assertIsNone(page.proc)

    def test_navigation_preserves_cached_market(self):
        app = Assistant.__new__(Assistant)
        home, market = Mock(), Mock()
        app.pages = {"首页": (home, None), "摆摊": (market, object())}
        app.caption, app.back = Mock(), Mock()
        app.active = "首页"
        app.show("摆摊")
        app.show("首页")
        app.show("摆摊")
        self.assertEqual(market.pack.call_count, 2)
        market.pack_forget.assert_called_once()

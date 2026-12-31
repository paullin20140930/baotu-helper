"""Headless lifecycle regression; no Windows hooks or OCR required."""
import ast
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock


def method(file, cls, name):
    tree = ast.parse((Path(__file__).resolve().parents[1] / file).read_text(encoding='utf-8'))
    node = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
    fn = next(n for n in node.body if isinstance(n, ast.FunctionDef) and n.name == name)
    scope = {}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), file, 'exec'), scope)
    return scope[name]


class MonitorNavigationTests(unittest.TestCase):
    def test_live_monitor_survives_navigation(self):
        leave = method('mhxy/yacha_desktop.py', 'Yacha', 'leave')
        for mode in ('天地', '梦魇夜叉'):
            page = SimpleNamespace(mode=mode, stop_event=object(), keys=None, shutdown=Mock())
            self.assertTrue(leave(page))
            page.shutdown.assert_not_called()

    def test_static_overlay_cleanup(self):
        leave = method('mhxy/yacha_desktop.py', 'Yacha', 'leave')
        page = SimpleNamespace(stop_event=None, keys=None, shutdown=Mock(return_value=True))
        self.assertTrue(leave(page))
        page.shutdown.assert_called_once()

    def test_independent_binding_survives_navigation(self):
        leave = method('mhxy/yacha_desktop.py', 'Yacha', 'leave')
        page = SimpleNamespace(stop_event=None, keys=SimpleNamespace(target=123), bind_timer=None, shutdown=Mock())
        self.assertTrue(leave(page))
        page.shutdown.assert_not_called()

    def test_shutdown_stops_monitor(self):
        shutdown = method('mhxy/yacha_desktop.py', 'Yacha', 'shutdown')
        page = SimpleNamespace(keys=object(), reset_status=Mock(), stop_monitor=Mock(return_value=True))
        self.assertTrue(shutdown(page))
        page.reset_status.assert_called_once()
        page.stop_monitor.assert_called_once()

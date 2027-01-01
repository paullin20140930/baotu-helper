import unittest
from unittest.mock import patch, Mock
from types import SimpleNamespace
from mhxy import session_state as s

class SessionTests(unittest.TestCase):
    def test_exact_identity_only(self):
        with patch.object(s, 'describe', return_value=[1, 2, 'game.exe']):
            self.assertEqual(s.resolve([1, 2, 'game.exe']), (1, 2))
            self.assertIsNone(s.resolve([1, 3, 'game.exe']))
            self.assertIsNone(s.resolve([1, 2, 'other.exe']))
            self.assertIsNone(s.resolve(['1', 2, 'game.exe']))
    def test_restore_hidden_monitor_without_navigation(self):
        page = Mock()
        app = SimpleNamespace(ui_state=SimpleNamespace(data={'session.monitors': {'梦魇夜叉': {'window': [1,2,'game.exe'], 'running': True}}}, log=Mock()), spawns=SimpleNamespace(suspended=False), ensure_page=Mock(return_value=page))
        with patch.object(s.sys, 'platform', 'win32'), patch.object(s, 'resolve', return_value=(1,2)):
            s.restore(app)
        page.begin.assert_called_once_with(None, bound_target=(1,2), restoring=True)
    def test_stale_binding_does_not_start(self):
        app = SimpleNamespace(ui_state=SimpleNamespace(data={'session.monitors': {'天地': {'window': [1,2,'game.exe'], 'running': True}}}, log=Mock()), spawns=SimpleNamespace(suspended=False), ensure_page=Mock())
        with patch.object(s.sys, 'platform', 'win32'), patch.object(s, 'resolve', return_value=None):
            s.restore(app)
        app.ensure_page.assert_not_called()

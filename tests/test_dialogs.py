import unittest
from unittest.mock import Mock, patch

from mhxy.dialogs import center_dialog, centered, _native


class DialogTests(unittest.TestCase):
    def test_secondary_monitor(self):
        self.assertEqual(centered(-1600, 50, 1000, 700, 400, 200), (-1300, 300))

    @patch("mhxy.dialogs.sys.platform", "darwin")
    def test_nested_owner_uses_main_window(self):
        owner, dialog = Mock(), Mock()
        root = owner._root.return_value
        root.winfo_rootx.return_value = 100
        root.winfo_rooty.return_value = 80
        root.winfo_width.return_value = 900
        root.winfo_height.return_value = 600
        dialog.winfo_width.return_value = dialog.winfo_height.return_value = 1
        dialog.winfo_reqwidth.return_value = 300
        dialog.winfo_reqheight.return_value = 200
        center_dialog(dialog, owner)
        dialog.geometry.assert_called_once_with("+400+280")

    def test_cancel_preserved(self):
        self.assertIs(_native(lambda: False)(), False)

    def test_windows_activation_and_cleanup(self):
        import ctypes
        from types import SimpleNamespace
        root, user = Mock(), Mock()
        root._root.return_value = root
        root.winfo_rootx.return_value = -1000
        root.winfo_rooty.return_value = 0
        root.winfo_width.return_value = 800
        root.winfo_height.return_value = 600
        user.SetWindowsHookExW.return_value = 123

        def rect(hwnd, pointer):
            pointer._obj.right = 400
            pointer._obj.bottom = 200
            return True

        user.GetWindowRect.side_effect = rect
        user.GetClassNameW.side_effect = lambda h, buf, n: setattr(buf, "value", "#32770")

        def show(parent):
            callback = user.SetWindowsHookExW.call_args[0][1]
            callback(5, 99, 0)
            callback(5, 100, 0)
            raise RuntimeError("closed")

        api = SimpleNamespace(WinDLL=lambda name: user, windll=Mock(),
                              WINFUNCTYPE=lambda *args: lambda fn: fn,
                              c_void_p=ctypes.c_void_p, c_ssize_t=ctypes.c_ssize_t,
                              c_int=ctypes.c_int, byref=ctypes.byref,
                              create_unicode_buffer=ctypes.create_unicode_buffer)
        with patch("mhxy.dialogs.sys.platform", "win32"), patch("mhxy.dialogs.ctypes", api):
            with self.assertRaises(RuntimeError):
                _native(show)(parent=root)
        user.SetWindowPos.assert_called_once()
        self.assertEqual(user.SetWindowPos.call_args[0][2:4], (-800, 200))
        user.UnhookWindowsHookEx.assert_called_once()

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from mhxy.floating import Floating


class FloatingTests(unittest.TestCase):
    def test_click_vs_drag(self):
        floating = Floating.__new__(Floating)
        floating.window = Mock()
        floating.window.winfo_x.return_value = 80
        floating.window.winfo_y.return_value = 10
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
        callbacks["<ButtonRelease-1>"](start)
        toggle.assert_not_called()
        callbacks["<ButtonPress-1>"](start)
        callbacks["<ButtonRelease-1>"](start)
        toggle.assert_called_once()

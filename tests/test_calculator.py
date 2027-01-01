import unittest
from unittest.mock import Mock, patch

from mhxy.calculator import Calculator, calculator_position
from mhxy.floating import Floating


class CalculatorTests(unittest.TestCase):
    def calculate(self, keys):
        calc = Calculator()
        for key in keys:
            text = calc.press(key)
        return text

    def test_basic_arithmetic(self):
        for keys, result in [("9-12=", "-3"), ("8/4=", "2"), ("9*8=", "72"),
                             (".1+.2=", "0.3"), ("10-3+2=", "9"), ("7+*2=", "14")]:
            self.assertEqual(self.calculate(keys), result)

    def test_limits_and_reset(self):
        self.assertEqual(self.calculate("12345678901"), "1234567890")
        self.assertEqual(self.calculate("2+12345678901="), "1234567892")
        self.assertEqual(self.calculate("12⌫3="), "13")
        self.assertEqual(self.calculate("7/0="), "不能除以零")
        self.assertEqual(self.calculate("7/0=8+1="), "9")
        self.assertEqual(self.calculate("7*3C2="), "2")

    def test_opens_directly_above_floating_status(self):
        # Right edges align and the calculator's bottom touches the float's top.
        self.assertEqual(calculator_position(500, 400, 220, 180, 210), (540, 190))
        # If there is not enough space above, stop at the top screen edge.
        self.assertEqual(calculator_position(500, 120, 220, 180, 210), (540, 0))

    @patch("mhxy.calculator.open_calculator")
    def test_one_window_without_toggling_hotkeys(self, create):
        floating = Floating.__new__(Floating)
        floating.app, floating.window, floating.calculator = Mock(), Mock(), None
        floating.show_calculator(None)
        floating.show_calculator(None)
        create.assert_called_once_with(floating.app.root, floating.window)
        create.return_value.focus_force.assert_called_once()
        floating.app.hotkeys_running.assert_not_called()

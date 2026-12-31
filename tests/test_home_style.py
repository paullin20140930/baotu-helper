import unittest
from unittest.mock import Mock, patch

from mhxy import desktop
from mhxy.navigation import FEATURES, FeatureCard, Navigation


class HomeStyleTests(unittest.TestCase):
    @patch.object(desktop.tk, "Button")
    def test_action_colors(self, factory):
        colors = set()
        for role in ("primary", "secondary", "danger"):
            command = Mock()
            desktop.button(Mock(), "操作", command, role)
            options = factory.call_args.kwargs
            self.assertIs(options["command"], command)
            self.assertNotEqual(options["fg"], options["bg"])
            colors.add(options["bg"])
        self.assertEqual(len(colors), 3)

    def test_cards_and_navigation(self):
        try:
            root = desktop.tk.Tk()
        except desktop.tk.TclError as exc:
            self.skipTest(str(exc))
        self.addCleanup(root.destroy)
        root.withdraw()
        nav = Navigation(root, Mock())
        nav.select("首页")
        self.assertEqual(list(nav.tabs), ["首页", *FEATURES])
        for name in FEATURES:
            card = FeatureCard(root, name, Mock())
            card.fit(240)
            self.assertFalse(card.arrow.winfo_manager())
            card.fit(330)
            self.assertEqual(card.arrow.winfo_manager(), "grid")
            self.assertTrue(card.icon.find_all())
